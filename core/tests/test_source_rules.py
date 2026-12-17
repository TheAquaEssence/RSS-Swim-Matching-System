"""Source-level checks: emitted flag codes are registered; config has one owner."""

import ast
import re
from pathlib import Path

from core.flags import FLAG_CODES
from core.scoring.config import SCORING_WEIGHTS
from solvers.python_cpsat.engine.config import CPSAT

ROOT = Path(__file__).resolve().parents[2]
FLAG_NAME = re.compile(r"(^|_)flags?(_codes)?$")


def _production_trees():
    paths = [ROOT / "start.py"]
    for folder in ("backend", "core", "solvers", "frontend", "data_generation", "scripts"):
        paths += sorted((ROOT / folder).rglob("*.py"))
    return {
        path.relative_to(ROOT).as_posix(): ast.parse(path.read_text(encoding="utf-8-sig"))
        for path in paths
        if "tests" not in path.relative_to(ROOT).parts
    }


def _is_text(node, pattern=None):
    return (
        isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and (pattern is None or bool(pattern.search(node.value)))
    )


def _literals(node):
    """String literals that an expression can put into a flag-code container."""
    if _is_text(node):
        yield node.lineno, node.value
    elif isinstance(node, ast.JoinedStr):
        yield node.lineno, "<f-string>"
    elif isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        for item in node.elts:
            yield from _literals(item)
    elif isinstance(node, ast.BinOp):
        yield from _literals(node.left)
        yield from _literals(node.right)
    elif isinstance(node, ast.BoolOp):
        for item in node.values:
            yield from _literals(item)
    elif isinstance(node, ast.IfExp):
        yield from _literals(node.body)
        yield from _literals(node.orelse)


def _is_flags(node, names):
    if isinstance(node, ast.Name):
        return node.id in names or bool(FLAG_NAME.search(node.id))
    if isinstance(node, ast.Attribute):
        return bool(FLAG_NAME.search(node.attr))
    if isinstance(node, ast.Subscript):
        return _is_text(node.slice, FLAG_NAME) or _is_flags(node.value, names)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        if node.func.attr in ("get", "setdefault") and node.args and _is_text(node.args[0], FLAG_NAME):
            return True
        return _is_flags(node.func.value, names)
    return False


def _aliases(tree):
    """Variables stored under a "flag_codes" key, such as `'flag_codes': merged`."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if _is_text(key, FLAG_NAME) and isinstance(value, ast.Name):
                    yield value.id


def _callee(call):
    return getattr(call.func, "id", None) or getattr(call.func, "attr", None)


def _returned_literals(functions, name, index, seen):
    """Literals that function `name` returns at tuple position `index`."""
    if (name, index) in seen:
        return
    seen.add((name, index))
    for path, function in functions.get(name, []):
        for node in ast.walk(function):
            if not isinstance(node, ast.Return) or node.value is None:
                continue
            value = node.value
            if isinstance(value, ast.Call):
                yield from _returned_literals(functions, _callee(value), index, seen)
                continue
            if index is not None and isinstance(value, ast.Tuple):
                value = value.elts[index]
            for line, code in _literals(value):
                yield path, line, code


def emitted_flag_codes():
    """Return (path, line, code) for each literal flag code in production code."""
    trees = _production_trees()
    functions = {}
    for path, tree in trees.items():
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                functions.setdefault(node.name, []).append((path, node))

    found, seen = [], set()
    for path, tree in trees.items():
        names = set(_aliases(tree))
        for node in ast.walk(tree):
            values = []
            if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)) and node.value:
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for target in targets:
                    if isinstance(target, ast.Tuple) and isinstance(node.value, ast.Call):
                        for index, item in enumerate(target.elts):
                            if _is_flags(item, names):
                                found += _returned_literals(functions, _callee(node.value), index, seen)
                    elif _is_flags(target, names):
                        values.append(node.value)
            elif isinstance(node, ast.Dict):
                values += [value for key, value in zip(node.keys, node.values) if _is_text(key, FLAG_NAME)]
            elif isinstance(node, ast.Call):
                if (isinstance(node.func, ast.Attribute)
                        and node.func.attr in ("add", "append", "extend", "insert")
                        and _is_flags(node.func.value, names)):
                    values += node.args
                values += [kw.value for kw in node.keywords if kw.arg and FLAG_NAME.search(kw.arg)]
            for value in values:
                found += [(path, line, code) for line, code in _literals(value) if code]
    return found


def test_every_emitted_flag_code_is_registered():
    emitted = emitted_flag_codes()

    # One code per way of emitting, so the scan cannot silently stop seeing them.
    assert {code for _, _, code in emitted} >= {
        "non_response_swimmer_type",            # backend: append
        "ambiguous_teaching_history",           # setdefault(...).append
        "compatibility_below_50",               # list later stored as "flag_codes"
        "continuity_blocked_by_baby_capability",  # returned from a check function
        "pre_assigned_instructor_name_ambiguous",  # returned through two functions
        "missing_required_information",         # dict literal
        "continuity_pairing_conflict",          # append to a local flag list
    }
    unregistered = sorted(f"{path}:{line} {code}" for path, line, code in emitted if code not in FLAG_CODES)
    assert not unregistered, f"Add to core/flag_vocabulary.json: {unregistered}"


def _config_definitions(tree):
    """Yield (line, name) where a config table or one of its values is defined."""
    keys = set(SCORING_WEIGHTS) | set(CPSAT)
    for node in ast.walk(tree):
        pairs = []
        if isinstance(node, ast.Dict):
            pairs = [(k.value, v) for k, v in zip(node.keys, node.values) if _is_text(k)]
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)) and node.value:
            for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                if isinstance(target, ast.Name) and target.id in ("SCORING_WEIGHTS", "CPSAT"):
                    yield node.lineno, target.id
                elif isinstance(target, ast.Subscript) and _is_text(target.slice):
                    pairs.append((target.slice.value, node.value))
                elif (isinstance(target, ast.Attribute)
                        and isinstance(target.value, ast.Attribute)
                        and target.value.attr == "parameters"
                        and isinstance(node.value, ast.Constant)):
                    yield node.lineno, f"solver.parameters.{target.attr}"
        elif isinstance(node, ast.Call):
            pairs = [(kw.arg, kw.value) for kw in node.keywords]
        for key, value in pairs:
            if key in keys and isinstance(value, ast.Constant) and value.value is not None:
                yield value.lineno, key


def test_scoring_weights_and_cpsat_settings_have_one_owner():
    # Not covered: the size-based time limits in phase2_cpsat._resolve_time_limit_seconds.
    owners = {
        **{key: "core/scoring/config.py" for key in [*SCORING_WEIGHTS, "SCORING_WEIGHTS"]},
        **{key: "solvers/python_cpsat/engine/config.py" for key in [*CPSAT, "CPSAT"]},
    }
    misplaced = [
        f"{path}:{line} {name}"
        for path, tree in _production_trees().items()
        for line, name in _config_definitions(tree)
        if path != owners.get(name, "solvers/python_cpsat/engine/config.py")
    ]
    assert not misplaced, f"Define these only in their config module: {misplaced}"

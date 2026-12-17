"""Check the maintained navigation against this checkout, including local guidance."""

import ast
import re

import pytest

from scripts.task import ROOT, TASKS, locate


@pytest.mark.parametrize("task", TASKS.values(), ids=TASKS)
def test_task_targets_exist(task):
    for source in task.sources:
        locate(source)
    for target in task.tests:
        path, _, name = target.partition("::")
        file = ROOT / path
        assert file.exists(), path
        if name:
            tree = ast.parse(file.read_text(encoding="utf-8"))
            assert any(
                isinstance(node, ast.FunctionDef) and node.name == name
                for node in tree.body
            ), target


def test_history_route_uses_fixed_branch():
    wrapper, workflow = TASKS["history"].sources[-2:]
    path, _, call = wrapper.partition(":")
    function = "continuity_pass_fixed_rosters"
    assert call == f"= {function}("
    assert (
        workflow
        == f"solvers/python_cpsat/engine/fixed_class_workflow.py:def {function}("
    )
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.If)
            and isinstance(node.test, ast.Name)
            and node.test.id == "use_fixed_class_rosters"
        ):
            if any(
                isinstance(expr, ast.Call)
                and isinstance(expr.func, ast.Name)
                and expr.func.id == function
                for statement in node.body
                for expr in ast.walk(statement)
            ):
                return
    pytest.fail("The mapped call must run in the fixed-roster branch")


def test_navigation_links_and_size():
    guide = ROOT / "AGENTS.md"
    docs = [
        ROOT / "CONTRIBUTING.md",
        ROOT / "GLOSSARY.md",
        *(ROOT / "docs/agents").glob("*.md"),
    ]
    if guide.exists():
        assert guide.stat().st_size < 4000
        docs.append(guide)
    for doc in docs:
        for link in re.findall(r"\]\(([^)#]+)", doc.read_text(encoding="utf-8")):
            if "://" not in link:
                assert (doc.parent / link).exists(), f"{doc}: {link}"

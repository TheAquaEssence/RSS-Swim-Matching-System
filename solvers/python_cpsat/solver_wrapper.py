"""
Python CP-SAT Solver Wrapper

Bridges the app's JSON contract (request.json / result.json) to the
CP-SAT matching engine. Speaks the same protocol as the C++ solver.

Usage: python solver_wrapper.py <request.json> <result.json>
"""

import json
import os
import sys
import time
from pathlib import Path

# Add workspace root to sys.path so core/ and solvers/ are importable.
# This file may run from the source tree (workspace/solvers/python_cpsat/)
# or from a build-time copy (backend/build/solvers/python_cpsat/).
# Walk upward until we find a directory containing both core/ and solvers/.
def _find_workspace_root():
    d = os.path.abspath(os.path.dirname(__file__))
    for _ in range(10):
        d = os.path.dirname(d)
        if os.path.isdir(os.path.join(d, 'core')) and os.path.isdir(os.path.join(d, 'solvers')):
            return d
    # Fallback: two levels up (original layout)
    return os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))


def _resolve_app_root(request_path, request):
    app_root = request.get("app_root")
    if app_root:
        if not os.path.isabs(app_root):
            app_root = os.path.join(os.path.dirname(os.path.abspath(request_path)), app_root)
        return os.path.abspath(app_root)

    request_file = Path(request_path).resolve()
    for parent in request_file.parents:
        if parent.name == "jobs":
            return str(parent.parent)

    return workspace_root


def _to_contract_path(path, app_root):
    try:
        return Path(os.path.relpath(path, app_root)).as_posix()
    except ValueError:
        # Windows: path and app_root live on different drives (e.g. job dir
        # under a temp app-data drive while app_root is the install drive).
        return Path(path).resolve().as_posix()

workspace_root = _find_workspace_root()
sys.path.insert(0, workspace_root)

# Ensure user site-packages is on sys.path (needed when launched from
# GUI processes like AquaEssenceHost.exe where user packages may not
# be discoverable by default).
import site
_user_site = site.getusersitepackages()
if _user_site and _user_site not in sys.path:
    sys.path.insert(0, _user_site)

from core.roster_scope import InputValidationError
from core.scoring import CompatibilityScorer
from core.scoring.config import SCORING_RULES_VERSION
from core.flags import (
    FLAG_CODES,
    expand_flag_codes,
    get_highest_severity,
    get_primary_review_action,
)
from core.aqua_logging import (
    configure_component_logger,
    diagnostic_exception_type,
    install_uncaught_exception_logging,
    with_log_context,
)
from solvers.python_cpsat.engine.data_loader import DataLoader
from solvers.python_cpsat.engine.phase1_continuity import continuity_pass
from solvers.python_cpsat.engine.phase2_cpsat import compatibility_pass, diagnose_unassigned_swimmers
from solvers.python_cpsat.engine.hard_constraints import (
    individual_candidate_is_feasible, instructor_is_qualified, validate_hard_constraints,
)
from solvers.python_cpsat.engine.qualifications import qualification_gaps
from solvers.python_cpsat.engine.phase3_explainability import (
    generate_explanations,
    generate_summary_report,
    generate_output_csv,
)
from solvers.python_cpsat.engine.fixed_class_workflow import (
    preassigned_pass_fixed_rosters,
    validate_fixed_matches,
    compatibility_pass_fixed_rosters,
    continuity_pass_fixed_rosters,
)
from solvers.python_cpsat.engine.unassigned_reasons import diagnose_fixed_booking
try:
    from solvers.python_cpsat.engine.pdf_report import generate_pdf_report
except ImportError:
    generate_pdf_report = None

COMPONENT = "solver.python_cpsat"


def _get_unassigned_reason(swimmer, instructors):
    """Determine why a swimmer couldn't be matched."""
    if not any(instructor_is_qualified(swimmer, instructor) for instructor in instructors):
        # With no capabilities, the gaps are everything this swimmer requires.
        required = qualification_gaps(
            age=swimmer.age,
            age_needs=swimmer.age_needs,
            has_special_needs=swimmer.has_special_needs is not False,
            can_teach_babies=False,
            can_teach_adults=False,
            can_teach_adapted=False,
        )
        if required:
            return f"No {required[0]}-capable instructor available"
        return "Hard constraints eliminate all instructors"

    return "No instructor capacity remaining"


def _flag_summary(flag_codes):
    """Return the highest-severity flag description for result.json output."""
    if not flag_codes:
        return ''
    highest = get_highest_severity(flag_codes)
    primary = next(
        (
            code for code in flag_codes
            if FLAG_CODES.get(code, {}).get('severity') == highest
        ),
        flag_codes[0],
    )
    return FLAG_CODES.get(primary, {}).get('description', '')


def _result_class_id(match, classes):
    """Resolve an unambiguous class xID for the public result contract."""
    class_id = match.get('class_id')
    if class_id is not None:
        return str(class_id)

    instructor_id = str(match.get('instructor_id', '')).strip()
    if not instructor_id:
        return None
    candidates = {
        str(class_obj.class_id)
        for class_obj in classes.values()
        if str(class_obj.instructor_id or '').strip() == instructor_id
    }
    return next(iter(candidates)) if len(candidates) == 1 else None


def main(argv=None):
    logger = configure_component_logger(COMPONENT)
    install_uncaught_exception_logging(logger, COMPONENT)

    args = sys.argv[1:] if argv is None else list(argv)
    if len(args) != 2:
        logger.error("Invalid CLI arguments", extra={"event": "usage_error"})
        print("Usage: solver_wrapper.py <request.json> <result.json>", file=sys.stderr)
        return 1

    request_path, result_path = args

    with open(request_path, 'r') as f:
        request = json.load(f)

    data = request['data']
    config = request.get('config', {})
    job_id = request.get("job_id")

    job_dir = os.path.dirname(os.path.abspath(result_path))
    os.makedirs(job_dir, exist_ok=True)

    with with_log_context(job_id=job_id, solver_id="python_cpsat"):
        started = time.perf_counter()
        logger.info("Solver wrapper started", extra={"event": "wrapper_started"})

        try:
            # Resolve file paths (may be relative to app root).
            app_root = _resolve_app_root(request_path, request)

            def resolve(p):
                if not p:
                    return None
                if os.path.isabs(p):
                    return p
                return os.path.normpath(os.path.join(app_root, p))

            classes_path = resolve(data.get('classes', ''))
            swimmers_path = resolve(data.get('swimmers', ''))
            instructors_path = resolve(data.get('instructors', ''))
            historical_path = resolve(data.get('historical_pairings', ''))

            # Reference data directory
            ref = data.get('reference', {})
            source_dir = None
            for ref_file in ref.values():
                if ref_file:
                    source_dir = os.path.dirname(resolve(ref_file))
                    break
            if not source_dir:
                source_dir = os.path.join(workspace_root, 'data', 'source')
            if ref:
                from core.reference_snapshot import snapshot_references
                source_dir = snapshot_references(
                    ref, app_root, os.path.join(workspace_root, 'data', 'source'), job_dir,
                )
                ref = {key: os.path.join(source_dir, f'{key}.csv') for key in ref}

            logger.info("Resolved solver input paths", extra={"event": "wrapper_inputs_resolved"})

            from dataclasses import asdict, replace
            from solvers.python_cpsat.engine.booking_scores import (
                average_confidence, individual_scores, member_review, review_label, score_members, score_summary,
            )
            from solvers.python_cpsat.engine.claim_plan import best_count
            from solvers.python_cpsat.engine.partial_roster import prepare_partial_roster
            from solvers.python_cpsat.engine.slot_swaps import swap_message
            partial = prepare_partial_roster(
                classes_path, swimmers_path, instructors_path, historical_path, job_dir,
                reference_paths=(Path(source_dir) / "personality_colors.csv", Path(source_dir) / "instructor_styles.csv"),
                require_fixed_roster=config.get("require_fixed_roster", False),
            )
            classes_path = partial.paths['classes']
            swimmers_path = partial.paths['swimmers']
            instructors_path = partial.paths['instructors']
            historical_path = partial.paths['history']
            # Load only eligible entities through the unchanged strict validator.
            loader = DataLoader.from_files(
                classes_path=classes_path,
                swimmers_path=swimmers_path,
                instructors_path=instructors_path,
                historical_path=historical_path,
                source_dir=source_dir,
            )

            evidence_path = Path(job_dir) / "history_evidence.json"
            evidence = json.loads(evidence_path.read_text(encoding="utf-8")) if evidence_path.exists() else {}

            def history_facts(ids, assigned=None):
                """The protected relationship of each swimmer, or else the backup in use or with the most lessons."""
                facts = {}
                for sid in ids:
                    info = evidence.get(sid, {})
                    backups = info.get("backups", {})
                    if info.get("counts"):
                        facts[sid] = {key: info[key] for key in ("instructor_id", "counts", "familiar") if key in info}
                    elif backups:
                        iid = assigned if assigned in backups else max(
                            sorted(backups), key=lambda i: (best_count(backups[i]["counts"])[1], backups[i]["last"]))
                        facts[sid] = dict(instructor_id=iid, counts=backups[iid]["counts"], backup=True)
                return facts

            # Build scorer
            scorer = CompatibilityScorer(loader.color_rankings, loader.style_rankings)

            swimmers = loader.get_all_swimmers()
            instructors = loader.get_all_instructors()
            use_fixed_class_rosters = loader.uses_fixed_class_rosters()

            continuity_started = time.perf_counter()
            enable_continuity = config.get('enable_continuity', True)
            if use_fixed_class_rosters:
                individual_classes, pair_classes = loader.get_fixed_class_entities()
                (
                    preassigned_matches,
                    unmatched_individual_classes,
                    unmatched_pair_classes,
                    available_instructors,
                ) = preassigned_pass_fixed_rosters(
                    individual_classes,
                    pair_classes,
                    instructors,
                )
                for kept_match in preassigned_matches:
                    members = ([kept_match["swimmer"]] if kept_match["type"] == "individual" else
                               [kept_match["swimmer_1"], kept_match["swimmer_2"]])
                    total, values = score_members(members, loader.instructors[kept_match["instructor_id"]], scorer, loader)
                    kept_match["compatibility_score"] = total
                    if len(values) == 2:
                        kept_match["swimmer_1_score"], kept_match["swimmer_2_score"] = values
                kept = {m["class_id"] for m in preassigned_matches}
                for booking in loader.classes.values():
                    if booking.instructor_id is not None and booking.class_id not in kept:
                        raise InputValidationError(
                            f"Class {booking.class_id}: cannot keep this instructor. Check both swimmers' "
                            "exclusions, qualifications and instructor availability, or choose Reassign."
                        )
                plan = continuity_pass_fixed_rosters(
                    unmatched_individual_classes, unmatched_pair_classes, available_instructors,
                    loader.historical_pairings if enable_continuity else [],
                    evidence=evidence if enable_continuity else {},
                    locked={m["instructor_id"] for m in preassigned_matches},
                )
                # Reoptimizing around a staff choice must not erase a competing
                # continuity claim merely because the booking entered as fixed.
                for match in preassigned_matches:
                    for key in ("swimmer_id", "swimmer_1_id", "swimmer_2_id"):
                        sid = match.get(key)
                        previous = evidence.get(sid, {}).get("instructor_id")
                        if not previous or previous == match["instructor_id"] or not enable_continuity:
                            continue
                        previous_staff = loader.instructors.get(previous)
                        booked = [match[k] for k in ("swimmer", "swimmer_1", "swimmer_2") if match.get(k)]
                        if previous_staff and all(individual_candidate_is_feasible(s, previous_staff) for s in booked):
                            plan.displaced[sid] = dict(instructor_id=previous, reason="continuity_displaced")
                            plan.flag(sid, "continuity_displaced")
                            plan.disputed.add(sid)
                disputed_ids = plan.disputed
                swimmer_blocked_flags = plan.flags
            else:
                if enable_continuity:
                    continuity_matches, unmatched_swimmers, available_instructors, disputed_ids, swimmer_blocked_flags = continuity_pass(
                        swimmers, instructors, loader.historical_pairings
                    )
                else:
                    continuity_matches = []
                    unmatched_swimmers = swimmers
                    available_instructors = instructors
                    disputed_ids = set()
                    swimmer_blocked_flags = {}
            continuity_ms = round((time.perf_counter() - continuity_started) * 1000, 2)

            optimization_started = time.perf_counter()
            if use_fixed_class_rosters:
                optimized = compatibility_pass_fixed_rosters(
                    unmatched_individual_classes,
                    unmatched_pair_classes,
                    available_instructors,
                    scorer,
                    loader,
                    config=config, plan=plan, kept=preassigned_matches,
                )
                continuity_matches = preassigned_matches + [m for m in optimized if m["match_type"] == "continuity"]
                compatibility_matches = [m for m in optimized if m["match_type"] == "compatibility"]
            else:
                compatibility_kwargs = {'config': config} if config else {}
                compatibility_matches = compatibility_pass(
                    unmatched_swimmers, available_instructors, scorer, loader, **compatibility_kwargs
                )
            optimization_ms = round((time.perf_counter() - optimization_started) * 1000, 2)

            all_matches = continuity_matches + compatibility_matches
            validate_hard_constraints(
                all_matches,
                swimmers,
                instructors,
                loader.classes,
            )

            if use_fixed_class_rosters:
                validate_fixed_matches(all_matches, loader)

            assigned_ids = set()
            for m in all_matches:
                if m['type'] == 'pair':
                    assigned_ids.add(m['swimmer_1_id'])
                    assigned_ids.add(m['swimmer_2_id'])
                else:
                    assigned_ids.add(m['swimmer_id'])
            truly_unassigned = [s for s in swimmers if s.swimmer_id not in assigned_ids]
            if use_fixed_class_rosters:
                unassigned_diagnostics = {}
            else:
                unassigned_diagnostics = diagnose_unassigned_swimmers(
                    truly_unassigned,
                    unmatched_swimmers,
                    available_instructors,
                    scorer,
                    loader,
                    config=config,
                )
            truly_unassigned.extend(partial.swimmers)
            unassigned_diagnostics.update(partial.diagnostics)
            if use_fixed_class_rosters:
                assigned_classes = {match["class_id"] for match in all_matches}
                assignments_by_instructor = {match["instructor_id"]: match for match in all_matches}
                for key, cls in loader.classes.items():
                    if cls.class_id in assigned_classes:
                        continue
                    group = partial.groups.get(cls.class_id)
                    if group:
                        ids = group['ids']
                        loader.classes[key] = replace(
                            cls, swimmer_1_id=ids[0] if ids else None,
                            swimmer_2_id=ids[1] if len(ids) > 1 else None,
                        )
                        continue
                    ids = [sid for sid in (cls.swimmer_1_id, cls.swimmer_2_id) if sid is not None]
                    diagnostic = {
                        "class_id": str(cls.class_id),
                        **diagnose_fixed_booking(
                            cls, [loader.swimmers[sid] for sid in ids], instructors, assignments_by_instructor,
                            scorer=scorer, loader=loader, config=config,
                        ),
                    }
                    diagnostic["history_facts"] = history_facts(ids)
                    diagnostic["continuity"] = {
                        sid: plan.displaced[sid] for sid in ids if sid in plan.displaced
                    }
                    if cls.class_id in plan.swaps:
                        diagnostic["swap"] = plan.swaps[cls.class_id]
                        diagnostic["reason"] += " " + swap_message(diagnostic["swap"])
                    if cls.class_id in plan.shortage.get("open", ()):
                        diagnostic["shortage"] = plan.shortage
                        diagnostic["reason"] += " " + plan.shortage["message"]
                    locked = [a["class_id"] for a in diagnostic.get("reason_details", {}).get("competing_assignments", [])
                              if a["match_type"] == "pre-assigned"]
                    if locked:
                        diagnostic["reason"] += " Keep reserves eligible staff for " + ", ".join(locked) + "."
                    partial.groups[cls.class_id] = {"ids": ids, **diagnostic}
                    for sid in ids:
                        unassigned_diagnostics[sid] = diagnostic.copy()

            history_review_path = os.path.join(job_dir, 'history_review.json')
            if os.path.isfile(history_review_path):
                with open(history_review_path, encoding='utf-8') as handle:
                    history_reviews = json.load(handle)
                for sid, review in history_reviews.items():
                    history_flag = (
                        "ambiguous_teaching_history" if review.startswith("Ambiguous")
                        else "insufficient_teaching_history"
                    )
                    swimmer_blocked_flags.setdefault(sid, []).append(history_flag)

            for sid, diagnostic in unassigned_diagnostics.items():
                # Booking diagnostics may share a list with both swimmer rows.
                diagnostic = dict(diagnostic, flag_codes=list(diagnostic.get("flag_codes", [])))
                unassigned_diagnostics[sid] = diagnostic
                for code in swimmer_blocked_flags.get(sid, []):
                    for target in (diagnostic, partial.groups.get(diagnostic.get("class_id"), {})):
                        flags = target.setdefault("flag_codes", [])
                        if code not in flags:
                            flags.append(code)
                if use_fixed_class_rosters and sid in plan.displaced:
                    diagnostic["displaced_continuity"] = plan.displaced[sid]

            explain_started = time.perf_counter()
            annotated_matches = generate_explanations(
                all_matches, instructors, swimmers, scorer, loader,
                disputed_ids=disputed_ids,
                swimmer_flags=swimmer_blocked_flags,
            )
            explain_ms = round((time.perf_counter() - explain_started) * 1000, 2)

            output_csv_path = os.path.join(job_dir, 'classes_filled.csv')
            generate_output_csv(
                annotated_matches, loader.classes, output_csv_path,
                disputed_ids=disputed_ids,
                class_diagnostics=partial.groups,
                unassigned_names={s.swimmer_id: s.name for s in truly_unassigned if s.name != s.swimmer_id},
            )

            report = generate_summary_report(
                annotated_matches,
                sum(1 for m in continuity_matches if m.get('match_type') == 'continuity'),
                len(compatibility_matches),
                unassigned_count=len(truly_unassigned),
                preassigned_count=sum(1 for m in continuity_matches if m.get('match_type') == 'pre-assigned'),
            )
            report_path = os.path.join(job_dir, 'report.txt')
            if partial.diagnostics or partial.incomplete_instructors:
                report += '\n\nMissing information review\n'
                report += '\n'.join(
                    f"Swimmer {sid}: {item['reason']}"
                    for sid, item in partial.diagnostics.items()
                )
                report += '\n' + '\n'.join(
                    f"Instructor {item['instructor_id']}: missing {', '.join(item['missing_fields'])}"
                    for item in partial.incomplete_instructors
                )
            if use_fixed_class_rosters:
                report += "\n" + "\n".join(
                    f"Open booking {cid} · {g['reason']}" for cid, g in partial.groups.items() if g.get("ids")
                )
            with open(report_path, 'w', encoding='utf-8') as f:
                f.write(report)

            pdf_path = os.path.join(job_dir, 'matching_report.pdf')
            if generate_pdf_report is not None:
                generate_pdf_report(
                    pdf_path, annotated_matches, truly_unassigned,
                    len(continuity_matches), len(compatibility_matches),
                    loader.classes, disputed_ids=disputed_ids,
                    unassigned_diagnostics=unassigned_diagnostics,
                )

            from core.profiles.profile_reader import build_swimmer_profile, write_profiles_json

            review_profiles = {}
            if partial.swimmers:
                type_names = {key: value.swimmer_type_name for key, value in loader.swimmer_types.items()}
                for swimmer in partial.swimmers:
                    sid = swimmer.swimmer_id
                    row = partial.review_rows.get(sid)
                    # A missing record has only its booked ID and unknown values.
                    profile = build_swimmer_profile(row, type_names) if row is not None else asdict(swimmer)
                    review_profiles[sid] = {**profile, **partial.diagnostics[sid]}

            profiles_path = os.path.join(job_dir, 'profiles.json')
            write_profiles_json(
                output_path=profiles_path,
                swimmers_path=swimmers_path,
                instructors_path=instructors_path,
                colors_path=resolve(ref.get('personality_colors', '')),
                styles_path=resolve(ref.get('instructor_styles', '')),
                types_path=resolve(ref.get('swimmer_types', '')),
                review_profiles=review_profiles,
                assessed_ages={sid: (s.age, s.age_needs) for sid, s in loader.swimmers.items()},
            )

            total_assigned = sum(
                2 if m['type'] == 'pair' else 1
                for m in annotated_matches
            )
            summary = {
                **score_summary(annotated_matches),
                "classes": len(loader.classes),
                "assigned_swimmers": total_assigned,
                "unassigned_swimmers": len(truly_unassigned),
                "empty_classes": max(len(loader.classes) - len(annotated_matches), 0),
                "avg_confidence": average_confidence(annotated_matches),
            }

            if use_fixed_class_rosters:
                summary["usable_instructors"] = len(instructors)
                summary["assigned_bookings"] = len(annotated_matches)
                summary["unassigned_bookings"] = sum(bool(g.get("ids")) for g in partial.groups.values())
                summary["capacity_shortage"] = sum(
                    g.get("reason_code") in ("capacity_shortage", "competing_assignment")
                    for g in partial.groups.values()
                )
            if use_fixed_class_rosters and plan.quality:
                summary["quality"] = plan.quality
            if use_fixed_class_rosters and plan.shortage:
                summary["shortage"] = plan.shortage
            booking_slots = {
                cls.class_id: {
                    'day_of_week': cls.day_of_week,
                    'start_time': cls.start_time,
                    'end_time': cls.end_time,
                }
                for cls in loader.classes.values()
            } if use_fixed_class_rosters else {}

            serialized_matches = []
            for m in annotated_matches:
                flag_codes = m.get('flag_codes', [])
                class_id = _result_class_id(m, loader.classes)
                members_review = m.get("member_review") or member_review(m)
                entry = {
                    'class_id': class_id,
                    **booking_slots.get(class_id, {}),
                    'type': m['type'],
                    'instructor_id': m['instructor_id'],
                    'instructor_name': m.get('instructor_name', ''),
                    'confidence': m.get('confidence', 0),
                    'compatibility_score': m.get('compatibility_score'),
                    'assessed_count': sum(v is not None for v in individual_scores(m)),
                    'reason': m.get('reason_summary', ''),
                    'reason_summary': m.get('reason_summary', ''),
                    'match_type': m.get('match_type', 'compatibility'),
                    'explanation': m.get('explanation', ''),
                    "member_review": members_review,
                    "review_label": review_label(members_review),
                    'continuity_dispute': False,
                    'flag_codes': flag_codes,
                    'flags': expand_flag_codes(flag_codes),
                    'flag_summary': _flag_summary(flag_codes),
                    'review_action': get_primary_review_action(flag_codes),
                    'review_severity': get_highest_severity(flag_codes),
                }
                if entry["review_label"] != "Good match" and entry["review_severity"] in ("none", "info"):
                    entry["review_severity"] = "review"
                if m['type'] == 'pair':
                    entry['swimmer_1_id'] = m['swimmer_1_id']
                    entry['swimmer_2_id'] = m['swimmer_2_id']
                    entry['swimmer_1_name'] = m['swimmer_1'].name if hasattr(m.get('swimmer_1'), 'name') else str(m['swimmer_1_id'])
                    entry['swimmer_2_name'] = m['swimmer_2'].name if hasattr(m.get('swimmer_2'), 'name') else str(m['swimmer_2_id'])
                    entry['continuity_dispute'] = (
                        m.get('swimmer_1_id') in disputed_ids or
                        m.get('swimmer_2_id') in disputed_ids
                    )
                else:
                    entry['swimmer_id'] = m['swimmer_id']
                    entry['swimmer_name'] = m['swimmer'].name if hasattr(m.get('swimmer'), 'name') else str(m['swimmer_id'])
                    entry['continuity_dispute'] = m.get('swimmer_id') in disputed_ids
                members = [m['swimmer']] if m['type'] == 'individual' else [m['swimmer_1'], m['swimmer_2']]
                familiar = {
                    member.swimmer_id: [
                        iid for iid in evidence[member.swimmer_id]["familiar"]
                        if iid in loader.instructors and all(
                            individual_candidate_is_feasible(s, loader.instructors[iid]) for s in members
                        )
                    ] for member in members if member.swimmer_id in evidence
                }
                if use_fixed_class_rosters:
                    entry["history_facts"] = history_facts([s.swimmer_id for s in members], m["instructor_id"])
                    displaced = {s.swimmer_id: plan.displaced[s.swimmer_id] for s in members
                                 if s.swimmer_id in plan.displaced}
                    if displaced:
                        entry["displaced_continuity"] = displaced
                    for key in ("decision_reasons", "shortage", "history_measure", "num_sessions", "backup", "returning_swimmers",
                                "swimmer_1_score", "swimmer_2_score", "traits_missing"):
                        if key in m:
                            entry[key] = m[key]
                if familiar:
                    entry["familiar_instructors"] = familiar
                serialized_matches.append(entry)

            serialized_unassigned = []
            for s in truly_unassigned:
                diagnostic = unassigned_diagnostics.get(s.swimmer_id, {})
                flag_codes = diagnostic.get('flag_codes', [])
                reason = diagnostic.get('reason') or (
                    "No legal match met the minimum auto-assign compatibility threshold"
                    if 'below_min_auto_assign_score' in flag_codes
                    else _get_unassigned_reason(s, instructors)
                )
                reason = diagnostic.get('reason', reason)
                entry = {
                    'swimmer_id': s.swimmer_id,
                    'swimmer_name': s.name,
                    'age': s.age,
                    'has_special_needs': s.has_special_needs,
                    'reason': reason,
                    'flag_codes': flag_codes,
                    'flags': expand_flag_codes(flag_codes),
                    'flag_summary': _flag_summary(flag_codes),
                    'review_action': get_primary_review_action(flag_codes),
                    'review_severity': get_highest_severity(flag_codes),
                }
                for key, value in diagnostic.items():
                    if key != 'flag_codes':
                        entry[key] = value
                entry.update(booking_slots.get(entry.get('class_id'), {}))
                serialized_unassigned.append(entry)

            result = {
                "ok": True,
                "scoring_rules_version": SCORING_RULES_VERSION,
                "result_files": {
                    "classes_filled": _to_contract_path(output_csv_path, app_root),
                    "report": _to_contract_path(report_path, app_root),
                    **({"pdf": _to_contract_path(pdf_path, app_root)} if generate_pdf_report is not None and os.path.exists(pdf_path) else {}),
                    "profiles": _to_contract_path(profiles_path, app_root),
                },
                "summary": summary,
                "matches": serialized_matches,
                "unassigned": serialized_unassigned,
                "incomplete_instructors": partial.incomplete_instructors,
                "unassigned_groups": list(partial.groups.values()),
                "warnings": [group['reason'] for group in partial.groups.values()] + [
                    f"Instructor {item['instructor_id']}: profile incomplete, missing "
                    + ', '.join(item['missing_fields']) + ". Available where every needed permission is confirmed."
                    for item in partial.incomplete_instructors
                ],
            }
            logger.info(
                f"Solver phases completed continuity_ms={continuity_ms} optimization_ms={optimization_ms} explain_ms={explain_ms}",
                extra={
                    "event": "wrapper_completed",
                    "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                },
            )

        except InputValidationError as exc:
            result = {"ok": False, "error_kind": "invalid_input", "error": str(exc)}
        except Exception as e:
            logger.error(
                "Solver wrapper failed",
                extra={
                    "event": "wrapper_failed",
                    "exception_type": diagnostic_exception_type(e),
                    "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                },
            )
            # Preserve diagnostics in the private job result. Generation only
            # forwards messages explicitly marked as input validation errors.
            result = {
                "ok": False,
                "error": str(e) or "Solver execution failed",
            }

    with open(result_path, 'w') as f:
        json.dump(result, f, indent=2)
    logger.info(
        "result.json written",
        extra={"event": "wrapper_result_written", "job_id": job_id, "solver_id": "python_cpsat"},
    )


if __name__ == '__main__':
    raise SystemExit(main())

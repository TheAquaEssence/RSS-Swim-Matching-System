import csv
import io
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend import server
from backend.history_reduction import AMBIGUOUS, UNDATED, reduce_database_history
from backend.tests.roster_support import (
    _post_bundle, _test_services, complete_profile, make_bundle, mixed_files,
)
from core.reference_snapshot import snapshot_references
from core.scoring import RankingLoader
from frontend.xai_dashboard.what_if import WhatIfEngine


def test_history_conflicts_are_skipped_and_supplied_counts_preserved():
    details = {}
    result, reviews = reduce_database_history(
        'swimmer_id,instructor_id,session,num_sessions\n'
        '001,010,A,5\n001,011,B,1\n002,010,A,4\n002,010,B,3\n002,010,A,4\n003,011,A,6\n', details=details)
    # Counts without dates protect nobody. Each instructor stays a backup with the supplied count.
    assert len(result.splitlines()) == 1
    assert {sid: {iid: past['counts'] for iid, past in facts['backups'].items()} for sid, facts in details.items()} == {
        '001': {'010': {'reported': 5}, '011': {'reported': 1}},
        '002': {'010': {'reported': 7}}, '003': {'011': {'reported': 6}}}
    assert reviews == {'001': AMBIGUOUS, '002': UNDATED, '003': UNDATED}


def test_reduced_history_keeps_longer_relationship_first_in_continuity():
    from solvers.python_cpsat.engine.fixed_class_workflow import continuity_pass_fixed_rosters

    reduced, _ = reduce_database_history(
        'swimmer_id,instructor_id,session,num_sessions,history_version,evidence,slot_start,role\n'
        '001,010,A,2,1,estimated,2026-06-01/2026-06-08,regular\n'
        '002,010,A,4,1,estimated,2026-06-01/2026-06-22,regular\n'
        '002,010,B,3,1,estimated,2026-04-06/2026-04-20,regular\n')
    history = [SimpleNamespace(**{**row, 'num_sessions': int(row['num_sessions'])})
               for row in csv.DictReader(io.StringIO(reduced))]
    groups = [(SimpleNamespace(class_id=sid, session="", swimmer_1_id=sid), SimpleNamespace(
        swimmer_id=sid, swimmer_type_id="1", age=7, age_needs=None, has_special_needs=False)) for sid in ('001', '002')]
    instructor = SimpleNamespace(instructor_id='010', primary_color_id='1', secondary_color_id='1',
                                 primary_style_id='1', secondary_style_id='1', can_teach_babies=False,
                                 can_teach_adults=False, can_teach_adapted=False)
    from solvers.python_cpsat.engine.fixed_class_workflow import compatibility_pass_fixed_rosters
    instructor.first_name, instructor.last_name, instructor.name = "Synthetic", "Coach", "Synthetic Coach"
    plan = continuity_pass_fixed_rosters(groups, [], [instructor], history)
    matches = compatibility_pass_fixed_rosters(
        groups, [], [instructor], SimpleNamespace(score_match_value=lambda *args: 80),
        SimpleNamespace(get_style_code=None, swimmer_types={}), plan=plan)
    assert len(matches) == 1
    assert matches[0]['swimmer_id'] == '002'
    assert matches[0]['num_sessions'] == 7


def test_selected_rankings_are_snapshotted_and_reused_by_xai(tmp_path):
    source = Path('data/source').resolve()
    custom = tmp_path / 'custom.csv'
    content = (source / 'swimmer_type_color_rankings.csv').read_text()
    reader = csv.DictReader(io.StringIO(content))
    rows = list(reader)
    for row in rows:
        row['rank'] = str(5 - int(row['rank']))
    with custom.open('w', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=reader.fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    target = snapshot_references({'swimmer_type_color_rankings': str(custom)}, tmp_path, source, tmp_path)
    colors, _ = RankingLoader(target).load_all()
    original, _ = RankingLoader(str(source)).load_all()
    assert colors == {key: 5 - value for key, value in original.items()}
    custom.write_text('invalid after the run')
    engine = WhatIfEngine(SimpleNamespace(job_dir=tmp_path), source_dir=str(source))
    assert engine._color_rankings == colors
    manifest = json.loads((Path(target) / 'manifest.json').read_text())
    assert manifest['swimmer_type_color_rankings']['source'] == str(custom)


def test_invalid_selected_reference_never_falls_back(tmp_path):
    with pytest.raises(FileNotFoundError):
        snapshot_references({'swimmer_type_color_rankings': 'missing.csv'}, tmp_path,
                            Path('data/source').resolve(), tmp_path)


def test_pair_alternatives_check_second_member_and_capacity():
    members = [dict(swimmer_id='001', age=7, skill_level=3, has_special_needs=False, swimmer_type_id=1),
               dict(swimmer_id='002', age=7, skill_level=3, has_special_needs=True, swimmer_type_id=2)]
    instructor = dict(instructor_id='010', name='Synthetic Coach', primary_color_id=1,
                      secondary_color_id=2, primary_style_id=1, secondary_style_id=2,
                      can_teach_babies=False, can_teach_adults=False, can_teach_adapted=False)
    dm = SimpleNamespace(matches=[dict(type='pair', swimmer_1_id='001', swimmer_2_id='002', instructor_id='020'),
                                  dict(type='individual', swimmer_id='003', instructor_id='010')],
                         get_swimmer=lambda sid: next(s for s in members if s['swimmer_id'] == sid))
    engine = WhatIfEngine(dm)
    assert engine.group_profiles('001') == members
    assert set(engine.replacement_blocks(members, instructor)) == {'adapted', 'instructor already assigned to another group'}
    instructor['can_teach_adapted'] = True
    dm.matches.pop()
    assert engine.replacement_blocks(members, instructor) == []
    scores = engine.score_group(members, instructor)
    a, b = [s['score'] for s in scores['member_scores']]
    assert scores['score'] == round(2 * a * b / (a + b), 2)


def test_ambiguous_history_matches_pair_with_review_flag(tmp_path):
    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    assert _post_bundle(client, make_bundle(files=mixed_files(None))).status_code == 200
    for iid in ('00301', '00302'):
        complete_profile(client, iid)
    history = tmp_path / 'this_run_history.csv'
    history.write_text('swimmer_id,instructor_id,session\n00102,00301,A\n00102,00302,B\n')
    services.state.settings['last_selected_files']['historical_pairings'] = str(history)
    custom_rankings = tmp_path / 'chosen-colors.csv'
    custom_rankings.write_bytes(Path('data/source/swimmer_type_color_rankings.csv').read_bytes())
    services.state.settings['last_selected_files']['swimmer_type_color_rankings'] = str(custom_rankings)
    result = client.post('/api/generate', json={'assignment_choice': 'reassign'})
    assert result.status_code == 200, result.text
    pair = next(m for m in result.json()['matches'] if m['type'] == 'pair')
    assert 'ambiguous_teaching_history' in pair['flag_codes']
    assert any('continuity skipped' in warning for warning in result.json()['warnings'])
    manifest = json.loads((Path(services.state.last_job_dir) / 'reference_inputs' / 'manifest.json').read_text())
    assert manifest['swimmer_type_color_rankings']['source'] == str(custom_rankings)


def test_stored_note_text_never_blocks_an_explanation():
    engine = WhatIfEngine(SimpleNamespace(matches=[]))
    swimmer = dict(age=7, skill_level=3, has_special_needs=False, swimmer_type_id=1, notes="never test coach")
    coach = dict(name="Test Coach", can_teach_babies=True, can_teach_adults=True, can_teach_adapted=True)
    assert engine.check_constraints(swimmer, coach) == []


def test_current_run_cover_and_confirmed_gaps():
    from backend.history_reduction import history_csv

    events = []

    def add(iid, term, kind="actual", role="regular"):
        from datetime import date, timedelta
        stamp = date(2024, 1, 1) + timedelta(days=len(events))
        events.append(dict(swimmer_id="01", instructor_id=iid, session=term, history_version="1",
                           evidence=kind, slot_start=f"{stamp}T12:00", role=role))

    def check(instructor, count=None):
        details = {}
        _, reviews = reduce_database_history(history_csv(reversed(events)), details=details)
        assert not reviews
        assert details["01"].get("instructor_id") == instructor
        assert details["01"]["familiar"] == ["02", "03"]
        if count:
            assert details["01"]["counts"] == {"actual": count}

    for _ in range(20):
        add("02", "A")
    for _ in range(4):
        add("03", "B")
    check("03", 4)
    add("02", "B", role="cover")
    add("03", "C", "missed")
    check("03", 4)
    add("03", "Z")
    check("03", 5)
    add("02", "F")
    check("02", 1)
    add("02", "G", "missed")
    add("02", "H", "missed")
    # Missed lessons never end a relationship.
    check("02", 1)
    add("02", "I")
    check("02", 2)


def test_unordered_familiar_alternatives_are_stable():
    rows = ["01,02,A,20", "01,03,B,10", "01,04,C,5"]
    for order in (rows, rows[::-1]):
        details = {}
        text, reviews = reduce_database_history(
            "swimmer_id,instructor_id,session,num_sessions\n" + "\n".join(order), details=details)
        assert "01" in reviews and len(text.splitlines()) == 1
        assert details == {"01": {"familiar": ["02", "03", "04"], "backups": {
            iid: {"counts": {"reported": count}, "last": ""} for iid, count in (("02", 20), ("03", 10), ("04", 5))}}}

import csv
import io
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import server
from backend.jackrabbit_bundle import CLASSES_FILE
from backend.tests.roster_support import (
    _csv_text, _post_bundle, _test_services, complete_profile, make_bundle, mixed_files,
)
from core.roster_scope import validate_single_slot


@pytest.mark.parametrize('update', [
    {'day_of_week': 'Tuesday'}, {'start_time': '10:00', 'end_time': '10:30'},
    {'end_time': '09:45'}, {'start_time': '25:00'}, {'day_of_week': ''},
])
def test_reject_unsupported_slot(update):
    row = dict(class_id='001', day_of_week='Monday', start_time='09:00', end_time='09:30')
    with pytest.raises(ValueError):
        validate_single_slot([row, {**row, 'class_id': '002', **update}])


def test_same_slot_accepts_equivalent_formats():
    validate_single_slot([
        dict(class_id='001', day_of_week='Mon', start_time='9:00 AM', end_time='9:30 AM'),
        dict(class_id='002', day_of_week='monday', start_time='09:00', end_time='09:30'),
    ])


def setup_editor(tmp_path):
    services = _test_services(tmp_path)
    client = TestClient(server.create_app(services))
    assert _post_bundle(client, make_bundle(files=mixed_files('needs'))).status_code == 200
    response = client.get('/api/swimmers/current')
    assert response.status_code == 200, response.text
    return services, client, response.json()


def test_complete_swimmer_match_and_fresh_import(tmp_path):
    services, client, data = setup_editor(tmp_path)
    original = Path(services.state.settings['last_selected_files']['swimmers'])
    original_bytes = original.read_bytes()
    response = client.post('/api/swimmers/current', json={
        'version': data['version'], 'swimmer_id': '00101',
        'changes': {'has_special_needs': '0', 'swimmer_type_id': '1', 'notes': 'Synthetic, note'},
    })
    assert response.status_code == 200, response.text
    assert original.read_bytes() == original_bytes
    assert response.json()['swimmers'][0]['swimmer_id'] == '00101'
    assert response.json()['swimmers'][0]['notes'] == 'Synthetic, note'
    complete_profile(client, '00301')
    complete_profile(client, '00302')
    result = client.post('/api/generate', json={'selected_session_ids': [], 'assignment_choice': 'reassign'})
    assert result.status_code == 200, result.text
    assert result.json()['summary']['assigned_swimmers'] == 3
    assert result.json()['unassigned'] == []
    assert _post_bundle(client, make_bundle(files=mixed_files('needs'))).status_code == 200
    fresh = client.get('/api/swimmers/current').json()
    assert fresh['swimmers'][0]['has_special_needs'] == ''
    assert fresh['swimmers'][0]['swimmer_type_id'] == '8'
    assert client.post('/api/swimmers/current', json={
        'version': response.json()['version'], 'swimmer_id': '00101', 'changes': {'age': '7'},
    }).status_code == 409


@pytest.mark.parametrize('changes', [
    {'swimmer_id': '999'}, {'skill_level': '13'}, {'age': 'NaN'},
    {'has_special_needs': 'false'}, {'swimmer_type_id': '999'}, {'age': 7},
])
def test_invalid_edit_preserves_selection(tmp_path, changes):
    services, client, data = setup_editor(tmp_path)
    original = services.state.settings['last_selected_files']['swimmers']
    response = client.post('/api/swimmers/current', json={
        'version': data['version'], 'swimmer_id': '00101', 'changes': changes,
    })
    assert response.status_code == 400, response.text
    assert services.state.settings['last_selected_files']['swimmers'] == original


def test_stale_save_and_running_generation_rejected(tmp_path):
    services, client, data = setup_editor(tmp_path)
    body = {'version': data['version'], 'swimmer_id': '00101', 'changes': {'age': ''}}
    assert client.post('/api/swimmers/current', json=body).status_code == 200
    assert client.post('/api/swimmers/current', json=body).status_code == 409
    services.state.generate_in_progress = True
    assert client.post('/api/swimmers/current', json=body).status_code == 409


def test_mixed_slot_import_leaves_selected_run_unchanged(tmp_path):
    services, client, _ = setup_editor(tmp_path)
    original = dict(services.state.settings['last_selected_files'])
    files = mixed_files(None)
    reader = csv.DictReader(io.StringIO(files[CLASSES_FILE]))
    rows = list(reader)
    rows[-1]['Days'] = 'Tue'
    files[CLASSES_FILE] = _csv_text(CLASSES_FILE, [list(r.values()) for r in rows])
    response = _post_bundle(client, make_bundle(files=files))
    assert response.status_code == 400, response.text
    assert services.state.settings['last_selected_files'] == original


def test_failed_settings_save_preserves_source_and_selection(tmp_path, monkeypatch):
    services, client, data = setup_editor(tmp_path)
    original = services.state.settings['last_selected_files']['swimmers']
    def fail(*args):
        raise OSError('Synthetic write failure')
    monkeypatch.setattr(server, 'save_settings', fail)
    result = client.post('/api/swimmers/current', json={
        'version': data['version'], 'swimmer_id': '00101', 'changes': {'age': '9'},
    })
    assert result.status_code == 400
    assert services.state.settings['last_selected_files']['swimmers'] == original
    assert not list((tmp_path / 'data' / 'run_edits').glob('*.csv'))


@pytest.mark.skipif(not shutil.which("node"), reason="Node required for renderer workflow")
def test_swimmer_save_waits_for_source_refresh():
    """Close works as soon as the editor reports a save, even if rechecking failed."""
    frontend = Path(__file__).resolve().parents[2] / "frontend"
    script = r"""
    const assert = require("node:assert/strict");
    class Element {
      children = [];
      append(...nodes) { this.children.push(...nodes); }
      replaceChildren() { this.children = []; }
      add(option) { this.value ??= option.value; }
      addEventListener(type, handler) { this[type] = handler; }
      setAttribute() {}
      focus() { document.activeElement = this; }
      showModal() { this.open = true; }
      close() { this.open = false; }
    }
    const edit = new Element();
    global.document = {body: new Element(), createElement: () => new Element(), getElementById: () => edit};
    global.Option = class { constructor(text, value) { this.value = value; } };
    const swimmer = {swimmer_id: "007", first_name: "Example"};
    global.fetch = async (_, options) => {
      if (options.body) Object.assign(swimmer, JSON.parse(options.body).changes);
      return {ok: true, json: async () => ({swimmers: [swimmer], types: []})};
    };
    require("./swimmer_editor.js");
    const [dialog] = document.body.children;
    const [, , status, form] = dialog.children;
    const [selector, fields, save, close] = form.children;
    (async () => {
      for (const fail of [false, true]) {
        let finish;
        global.window = {AquaSettingsFiles: {refreshUiFromHost: () => new Promise((resolve, reject) => {
          finish = () => fail ? reject(new Error("offline")) : resolve();
        })}};
        await edit.click();
        assert.equal(document.activeElement, selector);
        const name = fields.children[0].children[0];
        name.value += "a";
        name.input();
        const saving = form.submit({preventDefault() {}});
        await new Promise(resolve => setImmediate(resolve));
        assert.equal(close.disabled, true);
        assert.equal(save.disabled, true);
        assert.doesNotMatch(status.textContent, /Saved/);
        finish();
        await saving;
        assert.match(status.textContent, fail ? /Saved.*Recheck sources/ : /Saved.*Run matching again/);
        assert.equal(close.disabled, false);
        close.click();
        assert.equal(dialog.open, false);
      }
    })();
    """
    subprocess.run(["node", "-e", script], cwd=frontend, check=True)

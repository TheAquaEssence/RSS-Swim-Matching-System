import json

from backend import server


def test_retired_default_profile_setting_is_ignored(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({
        "default_instructor_profile": {"can_teach_adapted": True}, "use_db_instructors": True,
    }), encoding="utf-8")
    settings = server.load_settings(path)
    server.validate_and_fixup(settings)
    assert settings["use_db_instructors"] is True
    assert "default_instructor_profile" not in settings

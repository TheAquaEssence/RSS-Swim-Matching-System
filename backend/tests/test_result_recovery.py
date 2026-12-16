import json

from backend.services.result_recovery import recover_result, remember_result


def test_recovery_rejects_missing_unassigned(tmp_path):
    job = tmp_path / "job_0123456789abcdef0123456789abcdef"
    job.mkdir()
    (job / "classes_filled.csv").write_text("class_id\n001\n", encoding="utf-8")
    result = {
        "ok": True,
        "matches": [],
        "unassigned": [],
        "result_files": {"classes_filled": "classes_filled.csv"},
        "summary": {},
    }
    remember_result(job)
    del result["unassigned"]
    (job / "result.json").write_text(json.dumps(result), encoding="utf-8")

    assert recover_result(tmp_path) == ""

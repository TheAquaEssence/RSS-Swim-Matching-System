"""Synthetic input and job paths for generation tests."""

from pathlib import Path

from backend import server


def make_generate_env(tmp_path: Path) -> tuple[Path, Path, dict]:
    jobs_dir = tmp_path / "jobs"
    solvers_dir = tmp_path / "solvers"
    solver_dir = solvers_dir / "python_cpsat"
    solver_dir.mkdir(parents=True)
    jobs_dir.mkdir()

    (solver_dir / "solver_wrapper.py").write_text("# fake solver\n", encoding="utf-8")

    classes_path = tmp_path / "classes.csv"
    classes_path.write_text("class_id,day_of_week,start_time,end_time\n1,Monday,09:00,09:30\n", encoding="utf-8")

    test_settings = server.make_default_settings()
    test_settings["last_selected_files"]["classes"] = str(classes_path)
    return jobs_dir, solvers_dir, test_settings

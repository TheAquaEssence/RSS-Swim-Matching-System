"""Check repository ignore rules without creating any swimmer files."""

import os
from pathlib import Path
import shutil
import subprocess


def test_swimmer_copies_ignored_but_public_inputs_trackable(tmp_path):
    # Exclude inherited repositories, templates and personal ignore rules.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    subprocess.run(["git", "init", "-q", "--template="], cwd=tmp_path, env=env, check=True)
    shutil.copyfile(Path(__file__).resolve().parents[2] / ".gitignore", tmp_path / ".gitignore")

    token = "a" * 32
    private = {
        f"data/imports/jackrabbit_{token}/swimmers.csv",
        f"data/run_edits/swimmers_{token}.csv",
        "data/imports/placeholder.tmp",
        "data/run_edits/placeholder.tmp",
    }
    public = {
        "data/source/swimmer_types.csv",
        "data/source/instructor_styles.csv",
        "examples/demo/matching/swimmers.csv",
        "examples/demo/database/instructors.csv",
    }
    result = subprocess.run(
        ["git", "-c", f"core.excludesFile={os.devnull}", "check-ignore", "--no-index",
         "--", *sorted(private | public)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert set(result.stdout.splitlines()) == private

from functools import partial

import pytest

from backend.tests.roster_support import _complete_files, make_bundle, mixed_files, pair_files


@pytest.mark.parametrize(
    "build", [_complete_files, pair_files, partial(mixed_files, "age")],
    ids=["complete", "pair", "mixed"],
)
def test_mutating_one_synthetic_bundle_leaves_a_fresh_one_unchanged(build):
    first = build()
    expected = make_bundle(files=dict(first))

    for filename in list(first):
        first[filename] += "mutated\r\n"
    first.clear()

    assert make_bundle(files=build()) == expected

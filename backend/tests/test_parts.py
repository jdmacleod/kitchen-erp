"""CI runs the suite in parts; between them they run every file once (#607)."""

from __future__ import annotations

from collections import Counter
from types import SimpleNamespace

import pytest

from tests import conftest, parts


def test_every_file_is_in_exactly_one_part_and_the_parts_are_even():
    tests = {f"tests/test_{n}.py": n % 17 + 1 for n in range(200)}
    whole = parts.assign(tests, 4)
    assert whole.keys() == tests.keys()
    assert set(whole.values()) == {1, 2, 3, 4}
    # Each part works it out for itself, from whatever order the files came in.
    assert parts.assign(dict(reversed(tests.items())), 4) == whole
    loads = Counter[int]()
    for file, part in whole.items():
        loads[part] += tests[file]
    assert max(loads.values()) - min(loads.values()) <= 17


@pytest.mark.parametrize("value", ["", "2", "0/4", "5/4", "1/0", "a/b", "1/4/2", " 1/4"])
def test_a_part_that_is_not_one_is_refused(value: str):
    with pytest.raises(ValueError, match="like 2/4"):
        parts.read(value)
    assert parts.read("2/4") == (2, 4)


def test_an_empty_part_stops_the_run_and_only_leaving_it_out_runs_everything():
    def select(value: str | None) -> list[str]:
        items = ["a test"]
        conftest.pytest_collection_modifyitems(SimpleNamespace(getoption=lambda _: value), items)
        return items

    with pytest.raises(pytest.UsageError, match="like 2/4"):
        select("")  # `--part "$PART"` with PART unset
    assert select(None) == ["a test"]

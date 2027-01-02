"""The bar for a receipt to file itself (22, 2Z.1, 2Z.2), and the trial's count (2Z.4, 2Z.5).
Pure; every value is invented."""

from __future__ import annotations

import dataclasses
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest

from app.ingest import filing_bar
from app.ingest.filing_bar import Reading, StoreEvidence
from app.services.filing_trial import Event, Trial, count

UPLOADED = date(2026, 5, 2)
GOOD = Reading(
    store_id="a",
    store=StoreEvidence(number_holders=("a",), merchant_fits=True),
    day=date(2026, 5, 1),
    printed_days=(date(2026, 5, 1),),
    year_guessed=False,
    uploaded_on=UPLOADED,
    total_printed=True,
    adds_up=True,
    flags=(),
    twins=0,
)


def on(day: date) -> dict:
    return {"day": day, "printed_days": (day,)}


def store(**evidence) -> dict:
    return {"store": StoreEvidence(**evidence)}


@pytest.mark.parametrize(
    "change",
    [
        {},
        on(UPLOADED),
        on(UPLOADED - timedelta(days=365)),
        {"printed_days": (date(2026, 5, 1), date(2026, 8, 1))},
        store(chosen_by_person=True),
        # A person's store needs no number, and the number's own route asks only for one holder.
        store(chosen_by_person=True, own_phone=True),
    ],
)
def test_a_receipt_inside_every_limit_meets_the_bar(change):
    result = filing_bar.judge(dataclasses.replace(GOOD, **change))
    assert result["met"] is True
    assert set(result["conditions"].values()) == {None}


@pytest.mark.parametrize(
    ("change", "condition", "reason"),
    [
        ({"store_id": None}, "store", "no_store"),
        (store(merchant_fits=True), "store", "no_store_number"),
        (store(merchant_fits=True, number_holders=("b",)), "store", "no_store_number"),
        (store(merchant_fits=True, number_holders=("a", "b")), "store", "number_shared"),
        (store(number_holders=("a",)), "store", "merchant_differs"),
        (store(merchant_fits=True, own_phone=True), "store", "phone_only"),
        (store(chosen_by_person=True, printed_elsewhere=True), "store", "printed_elsewhere"),
        ({"day": None}, "date", "no_date"),
        ({"printed_days": ()}, "date", "not_printed"),
        ({"year_guessed": True}, "date", "not_printed"),
        (on(UPLOADED + timedelta(days=1)), "date", "after_upload"),
        (on(UPLOADED - timedelta(days=366)), "date", "too_old"),
        ({"total_printed": False}, "total", "not_printed"),
        ({"adds_up": False}, "total", "does_not_add_up"),
        ({"flags": ("not_in_scan",)}, "flags", "flagged"),
        ({"twins": 1}, "twin", "possible_twin"),
    ],
)
def test_failing_any_one_condition_misses_the_bar(change, condition, reason):
    result = filing_bar.judge(dataclasses.replace(GOOD, **change))
    assert result["met"] is False
    assert {k: v for k, v in result["conditions"].items() if v} == {condition: reason}
    assert result["phone_only"] is (reason == "phone_only")


def test_a_phone_placed_store_is_tallied_only_when_nothing_else_failed():
    reading = dataclasses.replace(GOOD, **store(own_phone=True), twins=1)
    assert filing_bar.judge(reading)["phone_only"] is False


# --- the count -------------------------------------------------------------------

VALUES = {"store": "a", "date": "2026-05-01", "total": "9.0000", "items": ["4.00", "5.00"]}


class Log:
    """Stored results in order, as the database would return them."""

    def __init__(self) -> None:
        self.events: list[Event] = []

    def _add(self, stage: str, output: dict) -> None:
        at = datetime(2026, 5, 2, tzinfo=UTC) + timedelta(minutes=len(self.events))
        self.events.append(Event(stage, at, output))

    def read(self, *, met: bool = True, version: int = filing_bar.BAR_VERSION) -> str:
        key = str(uuid.uuid4())
        self._add(
            "file",
            {
                "purchase_id": key,
                "bar_version": version,
                "met": met,
                "phone_only": False,
                "conditions": {"store": None if met else "no_store_number", "date": None},
                "values": VALUES,
            },
        )
        return key

    def commit(self, key: str, **changed) -> None:
        self._add("committed", {"purchase_id": key, "values": {**VALUES, **changed}})

    def right(self, times: int, **kw) -> None:
        for _ in range(times):
            self.commit(self.read(**kw))

    @property
    def trial(self) -> Trial:
        return count(self.events)


def test_right_ones_count_and_a_recommit_counts_once():
    log = Log()
    log.right(2)
    key = log.read()
    log.commit(key)
    log.commit(key, total="9.00")  # the same amount, written shorter
    waiting = log.read()
    trial = log.trial
    assert (trial.in_a_row, trial.checked, trial.met, trial.waiting) == (3, 4, 4, 1)
    assert trial.wrong == [] and waiting


@pytest.mark.parametrize(
    ("field", "value"), [("store", "b"), ("date", "2026-05-02"), ("total", "9.01")]
)
def test_a_wrong_store_date_or_total_returns_the_count_to_zero(field, value):
    log = Log()
    log.right(3)
    key = log.read()
    log.commit(key, **{field: value})
    assert log.trial.in_a_row == 0
    assert [(str(w.purchase_id), w.differed) for w in log.trial.wrong] == [(key, [field])]
    log.right(2)
    assert log.trial.in_a_row == 2


def test_a_correction_made_later_returns_it_to_zero_then_and_it_never_counts_again():
    log = Log()
    early = log.read()
    log.commit(early)
    log.right(4)
    assert log.trial.in_a_row == 5
    log.commit(early, store="b")
    assert log.trial.in_a_row == 0
    log.right(1)
    log.commit(early)  # put back: it was still filed wrongly once
    assert log.trial.in_a_row == 1
    assert len(log.trial.wrong) == 1


def test_receipts_that_missed_the_bar_move_the_count_neither_way():
    log = Log()
    log.right(30, met=False)
    assert (log.trial.in_a_row, log.trial.checked, log.trial.met) == (0, 30, 0)
    assert log.trial.missed == {"store": 30}
    log.right(2)
    log.commit(log.read(met=False), total="1.00")
    assert log.trial.in_a_row == 2 and log.trial.wrong == []


def test_changed_item_amounts_are_told_apart_and_do_not_restart_the_count():
    log = Log()
    log.right(1)
    log.commit(log.read(), items=["4.50", "4.50"])
    assert (log.trial.in_a_row, log.trial.amounts_changed) == (2, 1)


def test_another_version_of_the_bar_starts_again():
    log = Log()
    log.right(5, version=filing_bar.BAR_VERSION + 1)
    log.right(1)
    assert (log.trial.in_a_row, log.trial.checked) == (1, 1)


def test_a_commit_or_a_failed_check_without_a_reading_is_ignored():
    log = Log()
    log.commit(str(uuid.uuid4()))
    log._add("file", {"ok": False, "error": "unexpected_error"})
    assert log.trial == Trial()

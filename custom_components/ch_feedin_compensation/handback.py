"""Hand the integration's history back to Home Assistant's own statistic.

Used when the Energy dashboard is switched back from the integration's
statistic to Home Assistant's own compensation (static rate or rate entity).
Home Assistant did not record its own compensation while the integration's
statistic was used, and it may restart its sum at 0 when it resumes. This
module copies the integration's hourly values into Home Assistant's statistic
for that period and shifts the sums Home Assistant recorded afterwards, so the
history is complete and continuous.

Rules:

* Only the period from the first hour that differs from the integration's
  statistic up to the hour Home Assistant resumed recording (``end``) is
  replaced. Hours Home Assistant recorded itself after resuming keep their
  values; only their running sums are shifted (recorder "adjust sum", long-
  and short-term statistics).
* The Energy dashboard must already use Home Assistant's own compensation
  again, and Home Assistant must have recorded at least one hour since then.
* Idempotent: the end hour is stored; a second run changes nothing unless the
  integration's values in the period changed (e.g. a later RMP correction) or
  the dashboard was switched to the integration and back again (new gap).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from functools import partial
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from homeassistant.components.recorder.models import StatisticData
from homeassistant.components.recorder.statistics import (
    async_import_statistics,
    get_metadata,
    statistics_during_period,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.recorder import get_instance

from .const import DOMAIN, LOGGER

if TYPE_CHECKING:
    from ch_feedin_compensation import StatRow

    from .engine import CompensationEngine

HOUR = timedelta(hours=1)
TOLERANCE = Decimal("0.0001")


@dataclass(frozen=True, slots=True)
class HandBackReport:
    """Outcome of a hand-back."""

    target: str
    start: datetime | None
    end: datetime | None
    rows: int
    old_total: Decimal
    new_total: Decimal
    written: bool
    warnings: tuple[str, ...] = field(default_factory=tuple)

    def as_dict(self) -> dict[str, Any]:
        """Return a service response."""
        return {
            "statistic_id": self.target,
            "start": self.start.isoformat() if self.start else None,
            "end": self.end.isoformat() if self.end else None,
            "hours_replaced": self.rows,
            "old_total_chf": float(round(self.old_total, 4)),
            "new_total_chf": float(round(self.new_total, 4)),
            "difference_chf": float(round(self.new_total - self.old_total, 4)),
            "written": self.written,
            "warnings": list(self.warnings),
        }


@dataclass(slots=True)
class _Row:
    start: datetime
    state: Decimal
    sum: Decimal


def _error(key: str, **placeholders: str) -> HomeAssistantError:
    return HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders=placeholders or None,
    )


async def _target_rows(engine: CompensationEngine, target: str) -> list[_Row]:
    result = await engine._run(
        statistics_during_period,
        engine.hass,
        datetime(2000, 1, 1, tzinfo=UTC),
        None,
        {target},
        "hour",
        None,
        {"state", "sum"},
    )
    return [
        _Row(
            datetime.fromtimestamp(r["start"], UTC),
            Decimal(str(r.get("state") or 0)),
            Decimal(str(r.get("sum") or 0)),
        )
        for r in result.get(target, [])
    ]


def _resume_hour(rows: list[_Row], after: datetime) -> datetime | None:
    """Return the first row after the last gap that starts at/after ``after``."""
    resume = None
    for previous, row in pairwise(rows):
        gap = row.start - previous.start > HOUR
        if gap and row.start > after:
            resume = row.start
    return resume


async def async_hand_back(
    engine: CompensationEngine, target: str, *, dry_run: bool
) -> HandBackReport:
    """Copy the integration's history into ``target`` (see module docstring)."""
    ours: list[StatRow] = await engine._rows()
    if not ours:
        raise _error("hand_back_no_statistic")
    meta = await engine._run(partial(get_metadata, engine.hass, statistic_ids={target}))
    if target not in meta:
        raise _error("hand_back_no_target", statistic_id=target)
    metadata = meta[target][1]
    rows = await _target_rows(engine, target)
    journal = engine._cache.data.journal
    stored = journal.hand_back if journal.hand_back.get("target") == target else {}

    our_states = {r.start: r.state for r in ours}
    our_end = ours[-1].start + HOUR
    until = datetime.fromisoformat(stored["until"]) if stored.get("until") else None
    resume = _resume_hour(rows, until or ours[0].start)
    if resume is not None:
        # Switched back (again): replace up to where Home Assistant resumed.
        end = resume
    elif until is not None:
        # Already handed back: only later corrections up to the same hour.
        end = until
    elif rows and rows[-1].start >= our_end - HOUR:
        # Recorded without interruption (dashboard never used the
        # integration's statistic): replace up to the integration's end.
        end = our_end
    else:
        raise _error("hand_back_not_resumed", statistic_id=target)

    by_hour = {r.start: r for r in rows}
    hours = sorted(h for h in our_states if h < end)
    # First hour whose value differs from the integration's.
    start = None
    previous_sum: Decimal | None = None
    for hour in hours:
        row = by_hour.get(hour)
        if row is None:
            differs = our_states[hour] != 0
        else:
            change = row.sum - (previous_sum if previous_sum is not None else 0)
            differs = abs(change - our_states[hour]) > TOLERANCE
            previous_sum = row.sum
        if differs:
            start = hour
            break
    if row_before := [r for r in rows if r.start < (start or end)]:
        base = row_before[-1].sum
    else:
        base = Decimal(0)

    warnings: list[str] = []
    planned: list[StatisticData] = []
    running = base
    if start is not None:
        for hour in (h for h in hours if h >= start):
            running += our_states[hour]
            planned.append(
                StatisticData(start=hour, state=float(running), sum=float(running))
            )
    if our_end < end:
        # The integration stopped before Home Assistant resumed.
        warnings.append("integration_gap")
    new_end_sum = running

    # Sum Home Assistant continues from at ``end``.
    after = [r for r in rows if r.start >= end]
    if (last_before := by_hour.get(end - HOUR)) is not None:
        old_end_sum = last_before.sum
    elif after:
        # Resumed after a gap; a new cycle starts at the state of that hour.
        old_end_sum = after[0].sum - after[0].state
    else:
        old_end_sum = new_end_sum
    delta = new_end_sum - old_end_sum
    old_total = rows[-1].sum if rows else Decimal(0)
    new_total = old_total + delta

    if start is None and abs(delta) <= TOLERANCE:
        return HandBackReport(target, None, end, 0, old_total, old_total, False)
    if dry_run:
        return HandBackReport(
            target,
            start,
            end,
            len(planned),
            old_total,
            new_total,
            False,
            tuple(warnings),
        )

    instance = get_instance(engine.hass)
    if abs(delta) > TOLERANCE:
        instance.async_adjust_statistics(
            target, start or end, float(delta), metadata["unit_of_measurement"] or ""
        )
    if planned:
        async_import_statistics(engine.hass, metadata, planned)
    await instance.async_block_till_done()
    journal.hand_back = {"target": target, "until": end.isoformat()}
    LOGGER.info(
        "Handed back %d hours to %s (%s to %s), total %s -> %s",
        len(planned),
        target,
        start,
        end,
        old_total,
        new_total,
    )
    return HandBackReport(
        target, start, end, len(planned), old_total, new_total, True, tuple(warnings)
    )

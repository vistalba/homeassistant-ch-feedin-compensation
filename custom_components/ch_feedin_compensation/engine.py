"""Statistic writer: computes compensation and (re)writes the external statistic.

See FSD appendix E. The statistic holds one row per hour: ``state`` is the
compensation of that hour in CHF, ``sum`` the cumulative compensation. A
correction rewrites every row from the start of the affected range up to the
newest row in one ``async_add_external_statistics`` call, so the invariant
``sum[h] = sum[h-1] + state[h]`` holds after every write.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from itertools import pairwise
from typing import Any

from ch_feedin_compensation import (
    CompensationCalculator,
    ConfigHistory,
    HourEnergy,
    HourResult,
    PriceData,
    PriceStatus,
    Quarter,
    QuarterSummary,
    RewritePlan,
    StatRow,
    Technology,
    find_inconsistency,
    plan_rewrite,
    summarize,
)
from ch_feedin_compensation.timeutil import (
    floor_hour,
    iter_hours,
    local_date,
    local_midnight_utc,
)
from homeassistant.components.recorder.models import (
    StatisticData,
    StatisticMeanType,
    StatisticMetaData,
)
from homeassistant.components.recorder.statistics import (
    async_add_external_statistics,
    get_last_statistics,
    statistics_during_period,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.recorder import get_instance

from .const import DOMAIN, LOGGER, STATISTIC_UNIT, SUM_TOLERANCE
from .store import CacheStore

HOUR = timedelta(hours=1)
EPOCH = datetime(2000, 1, 1, tzinfo=UTC)
LEGAL_START = local_midnight_utc(date(2026, 1, 1))
SHORT_TERM_WINDOW = timedelta(days=9)
RECOPY_WINDOW = timedelta(hours=48)
RECENT_WINDOW = timedelta(hours=3)
TOLERANCE = Decimal(str(SUM_TOLERANCE))
VERIFY_ATTEMPTS = 3
CLOSED_STATUSES = {PriceStatus.FINAL.value, PriceStatus.NO_RULE.value}

type PriceProvider = Callable[
    [datetime, datetime, ConfigHistory, dict[tuple[Quarter, Technology], Decimal]],
    Awaitable[PriceData],
]


class StatisticWriteError(HomeAssistantError):
    """The written statistic could not be verified."""


@dataclass(frozen=True, slots=True)
class WriteReport:
    """Outcome of a calculation run."""

    start: datetime
    end: datetime
    old_total: Decimal
    new_total: Decimal
    summaries: tuple[QuarterSummary, ...]
    written: bool
    warnings: tuple[str, ...] = ()
    notices: tuple[str, ...] = ()

    @property
    def difference(self) -> Decimal:
        """Return the change of the total in the range."""
        return self.new_total - self.old_total

    def as_dict(self) -> dict[str, Any]:
        """Return a service response."""
        return {
            "start": self.start.isoformat(),
            "end": self.end.isoformat(),
            "old_total_chf": float(round(self.old_total, 4)),
            "new_total_chf": float(round(self.new_total, 4)),
            "difference_chf": float(round(self.difference, 4)),
            "written": self.written,
            "quarters": [
                {
                    "quarter": str(s.quarter),
                    "energy_kwh": float(round(s.energy_kwh, 3)),
                    "compensation_chf": float(round(s.compensation_chf, 4)),
                    "status": s.status.value,
                    "rules": sorted(r.value for r in s.rules),
                    "reference_price_chf_kwh": None
                    if s.rmp_chf_kwh is None
                    else float(s.rmp_chf_kwh),
                }
                for s in self.summaries
            ],
            "warnings": list(self.warnings),
            "notices": list(self.notices),
        }


@dataclass(slots=True)
class SyncState:
    """Public state of the engine for entities and diagnostics."""

    total_chf: Decimal | None = None
    last_hour: datetime | None = None
    last_report: WriteReport | None = None
    energy_missing: bool = False
    errors: list[str] = field(default_factory=list)


def _dec(value: float | None) -> Decimal:
    return Decimal(0) if value is None else Decimal(str(value))


def _ts(value: float | datetime) -> datetime:
    if isinstance(value, datetime):
        return value.astimezone(UTC)
    return datetime.fromtimestamp(value, UTC)


def _worst(*statuses: str | None) -> str:
    summary = QuarterSummary(Quarter(2000, 1))
    summary.statuses.update(PriceStatus(s) for s in statuses if s)
    return summary.status.value


class CompensationEngine:
    """Compute and write the compensation statistic of one config entry."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        title: str,
        energy_entity: str,
        cache: CacheStore,
        price_provider: PriceProvider,
        *,
        start: datetime = LEGAL_START,
        write_enabled: bool = True,
        previous_statistic: str | None = None,
    ) -> None:
        """Initialise the engine.

        ``start``: nothing is calculated before this hour.
        ``write_enabled``: ``False`` is the demo mode (calculate only).
        ``previous_statistic``: hours before ``start`` are copied from this
        statistic, so switching the Energy dashboard changes nothing before
        ``start``. Without it, hours before ``start`` are not written.
        """
        self.hass = hass
        self.start = max(start, LEGAL_START)
        self.write_enabled = write_enabled
        self.previous_statistic = previous_statistic or None
        self.energy_entity = energy_entity
        self.statistic_id = f"{DOMAIN}:compensation_{entry_id.lower()}"
        self._title = title
        self._cache = cache
        self._prices = price_provider
        self.lock = asyncio.Lock()
        self.state = SyncState()

    @property
    def metadata(self) -> StatisticMetaData:
        """Return the metadata of the external statistic."""
        return StatisticMetaData(
            mean_type=StatisticMeanType.NONE,
            has_sum=True,
            name=f"{self._title} compensation",
            source=DOMAIN,
            statistic_id=self.statistic_id,
            unit_class=None,
            unit_of_measurement=STATISTIC_UNIT,
        )

    # -- recorder access --------------------------------------------------

    async def _run(self, func: Callable[..., Any], *args: Any) -> Any:
        return await get_instance(self.hass).async_add_executor_job(func, *args)

    async def _last_row(self) -> StatRow | None:
        result = await self._run(
            get_last_statistics,
            self.hass,
            1,
            self.statistic_id,
            False,
            {"state", "sum"},
        )
        rows = result.get(self.statistic_id)
        if not rows:
            return None
        row = rows[0]
        return StatRow(_ts(row["start"]), _dec(row.get("state")), _dec(row.get("sum")))

    async def _rows(self, start: datetime = EPOCH) -> list[StatRow]:
        result = await self._run(
            statistics_during_period,
            self.hass,
            start,
            None,
            {self.statistic_id},
            "hour",
            None,
            {"state", "sum"},
        )
        return [
            StatRow(_ts(r["start"]), _dec(r.get("state")), _dec(r.get("sum")))
            for r in result.get(self.statistic_id, [])
        ]

    async def _energy_bounds(self) -> tuple[datetime, datetime] | None:
        """Return (first hour >= start, end of last hour) of the energy stat."""
        last = await self._run(
            get_last_statistics, self.hass, 1, self.energy_entity, False, {"sum"}
        )
        rows = last.get(self.energy_entity)
        if not rows:
            return None
        end = _ts(rows[0]["start"]) + HOUR
        first = await self._run(
            statistics_during_period,
            self.hass,
            self.start,
            self.start + timedelta(days=400),
            {self.energy_entity},
            "hour",
            None,
            {"sum"},
        )
        first_rows = first.get(self.energy_entity)
        start = _ts(first_rows[0]["start"]) if first_rows else end - HOUR
        start = max(start, self.start)
        if self.previous_statistic is not None and (
            previous := await self._first_hour(self.previous_statistic)
        ):
            start = min(start, previous)
        return start, end

    async def _first_hour(self, statistic_id: str) -> datetime | None:
        """Return the first hour of a statistic."""
        months = await self._run(
            statistics_during_period,
            self.hass,
            EPOCH,
            None,
            {statistic_id},
            "month",
            None,
            {"change"},
        )
        rows = months.get(statistic_id)
        if not rows:
            return None
        month = _ts(rows[0]["start"])
        hours = await self._run(
            statistics_during_period,
            self.hass,
            month,
            month + timedelta(days=32),
            {statistic_id},
            "hour",
            None,
            {"change"},
        )
        rows = hours.get(statistic_id)
        return _ts(rows[0]["start"]) if rows else None

    async def _copy_plan(
        self, start: datetime, end: datetime, fallback: dict[datetime, Decimal]
    ) -> tuple[dict[datetime, Decimal], set[datetime]]:
        """Return copied values and hours to calculate before ``self.start``.

        Hours the previous statistic recorded normally are copied. Hours in a
        recording gap of it (Energy dashboard switched to the integration),
        including the partial hours at both ends of the gap, are calculated.
        Hours before its first row keep the value already written
        (``fallback``), otherwise 0. Without a previous statistic all hours
        before the start are 0.
        """
        end = min(end, self.start)
        if start >= end:
            return {}, set()
        hours = list(iter_hours(start, end))
        if self.previous_statistic is None:
            return dict.fromkeys(hours, Decimal(0)), set()
        first = await self._first_hour(self.previous_statistic)
        if first is None:
            return {h: fallback.get(h, Decimal(0)) for h in hours}, set()
        result = await self._run(
            statistics_during_period,
            self.hass,
            start - HOUR,
            end + HOUR,
            {self.previous_statistic, self.energy_entity},
            "hour",
            None,
            {"change"},
        )
        recorded = {
            _ts(row["start"]): _dec(row.get("change"))
            for row in result.get(self.previous_statistic, [])
        }
        # Hours the meter recorded: a switch only happens while it records.
        metered = {_ts(row["start"]) for row in result.get(self.energy_entity, [])}
        values: dict[datetime, Decimal] = {}
        calculate: set[datetime] = set()
        for hour in hours:
            if hour < first:
                values[hour] = fallback.get(hour, Decimal(0))
            elif (
                hour not in recorded
                # recording stopped during this hour
                or (hour + HOUR not in recorded and hour + HOUR in metered)
                # recording resumed during this hour
                or (hour - HOUR not in recorded and hour - HOUR in metered)
            ):
                # Placeholder, replaced by the calculated value if there is one
                # (no energy or before the legal start: stays as it is).
                values[hour] = fallback.get(hour, Decimal(0))
                calculate.add(hour)
            else:
                values[hour] = recorded[hour]
        return values, calculate

    async def _energy(
        self, start: datetime, end: datetime, now: datetime
    ) -> list[HourEnergy]:
        """Return fed-in energy per hour; hours without data count as 0 kWh."""
        hourly = await self._run(
            statistics_during_period,
            self.hass,
            start,
            end,
            {self.energy_entity},
            "hour",
            {"energy": "kWh"},
            {"change"},
        )
        by_hour = {
            _ts(r["start"]): _dec(r.get("change"))
            for r in hourly.get(self.energy_entity, [])
        }
        quarters = await self._quarter_hours(max(start, now - SHORT_TERM_WINDOW), end)
        hours: list[HourEnergy] = []
        for hour in iter_hours(start, end):
            kwh = by_hour.get(hour, Decimal(0))
            parts = quarters.get(hour)
            if parts is not None and abs(sum(parts, Decimal(0)) - kwh) > Decimal(
                "0.001"
            ):
                parts = None
            hours.append(HourEnergy(hour, kwh, parts))
        return hours

    async def _quarter_hours(
        self, start: datetime, end: datetime
    ) -> dict[datetime, tuple[Decimal, Decimal, Decimal, Decimal]]:
        """Aggregate 5-minute statistics to quarter hours where complete."""
        if start >= end:
            return {}
        short = await self._run(
            statistics_during_period,
            self.hass,
            start,
            end,
            {self.energy_entity},
            "5minute",
            {"energy": "kWh"},
            {"change"},
        )
        buckets: dict[datetime, list[Decimal]] = defaultdict(lambda: [Decimal(0)] * 4)
        counts: dict[datetime, int] = defaultdict(int)
        for row in short.get(self.energy_entity, []):
            moment = _ts(row["start"])
            hour = floor_hour(moment)
            buckets[hour][moment.minute // 15] += _dec(row.get("change"))
            counts[hour] += 1
        return {
            hour: (parts[0], parts[1], parts[2], parts[3])
            for hour, parts in buckets.items()
            if counts[hour] == 12
        }

    # -- public API -------------------------------------------------------

    def mark_dirty(self, start: datetime) -> None:
        """Request recalculation from ``start`` at the next sync."""
        journal = self._cache.data.journal
        start = floor_hour(start)
        if journal.dirty_from is None or start < journal.dirty_from:
            journal.dirty_from = start

    def open_quarters(self) -> list[Quarter]:
        """Return quarters whose written values are not final yet."""
        return sorted(
            Quarter.parse(q)
            for q, info in self._cache.data.journal.quarters.items()
            if info.get("status") not in CLOSED_STATUSES
        )

    def check_reference_prices(
        self,
        history: ConfigHistory,
        rmp: dict[tuple[Quarter, Technology], Decimal],
    ) -> list[Quarter]:
        """Mark quarters dirty whose reference price appeared or changed.

        ``rmp`` maps (quarter, technology) to CHF/kWh.
        """
        changed: list[Quarter] = []
        for key, info in self._cache.data.journal.quarters.items():
            quarter = Quarter.parse(key)
            technology = history.at(quarter.first_day).technology
            price = rmp.get((quarter, technology))
            if price is None:
                continue
            written = info.get("rmp")
            status = info.get("status")
            if status == PriceStatus.NO_RULE.value:
                continue
            if written is None or abs(Decimal(written) - price) > TOLERANCE:
                changed.append(quarter)
                self.mark_dirty(quarter.start)
        if changed:
            LOGGER.info(
                "Reference price published or corrected for %s, recalculating",
                ", ".join(str(q) for q in changed),
            )
        return changed

    async def async_sync(self, history: ConfigHistory, now: datetime) -> None:
        """Bring the statistic up to date (append, corrections, self-check)."""
        async with self.lock:
            journal = self._cache.data.journal
            bounds = await self._energy_bounds()
            self.state.energy_missing = bounds is None
            if bounds is None:
                return
            first_hour, energy_end = bounds
            today = local_date(now)
            if not self.write_enabled:
                await self._sync_demo(history, first_hour, energy_end, now)
                journal.last_daily = today
                return
            last = await self._last_row()
            start = journal.dirty_from
            floor = first_hour
            if journal.start != self.start:
                # Start date changed: rows before the new start become 0,
                # hours between a later old start and an earlier new one are added.
                if last is not None and journal.start is not None:
                    floor = min(journal.start, self.start)
                    start = min(start or floor, floor)
                journal.start = self.start
            if journal.energy is None:
                journal.energy = self.energy_entity
            if (journal.previous, journal.energy) != (
                self.previous_statistic,
                self.energy_entity,
            ):
                # Source changed: rewrite everything.
                if last is not None:
                    ours = await self._first_hour(self.statistic_id)
                    floor = min(floor, ours or floor)
                    start = floor
                journal.previous = self.previous_statistic
                journal.energy = self.energy_entity
            recent = floor_hour(now - RECENT_WINDOW)
            if last is not None and self.previous_statistic and recent < self.start:
                # Before the start date: a gap of the previous statistic is only
                # recognised an hour later; re-evaluate the last hours.
                start = min(start or recent, recent)
            if last is None:
                start = first_hour
            elif journal.last_daily != today:
                for quarter in self.open_quarters()[:1]:
                    start = min(start or quarter.start, quarter.start)
                if (broken := await self._integrity_check()) is not None:
                    LOGGER.warning("Statistic inconsistent at %s, repairing", broken)
                    start = min(start or broken, broken)
                recent = floor_hour(now - RECOPY_WINDOW)
                if self.previous_statistic is not None and recent < self.start:
                    # Pick up late rows of the previous statistic.
                    start = min(start or recent, recent)
            if start is not None:
                start = max(start, floor)
                if start < energy_end:
                    await self._rewrite(history, start, energy_end, now, write=True)
                journal.dirty_from = None
            elif last is not None and last.start + HOUR < energy_end:
                await self._append(history, last, energy_end, now)
            journal.last_daily = today
            last = await self._last_row()
            if last is not None:
                self.state.total_chf = last.sum
                self.state.last_hour = last.start

    async def _sync_demo(
        self,
        history: ConfigHistory,
        first_hour: datetime,
        energy_end: datetime,
        now: datetime,
    ) -> None:
        """Demo mode: calculate from the start, write nothing."""
        journal = self._cache.data.journal
        due = (
            self.state.last_report is None
            or journal.dirty_from is not None
            or journal.last_daily != local_date(now)
        )
        if not due or first_hour >= energy_end:
            return
        report = await self._rewrite(history, first_hour, energy_end, now, write=False)
        self.state.last_report = report
        self.state.total_chf = report.new_total
        self.state.last_hour = energy_end - HOUR
        journal.dirty_from = None

    async def async_backfill(
        self,
        history: ConfigHistory,
        start: datetime,
        end: datetime | None,
        now: datetime,
        *,
        dry_run: bool,
    ) -> WriteReport:
        """Recalculate a range on request (action ``backfill``)."""
        async with self.lock:
            bounds = await self._energy_bounds()
            if bounds is None:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="energy_statistic_missing",
                    translation_placeholders={"entity": self.energy_entity},
                )
            first_hour, energy_end = bounds
            start = max(floor_hour(start), first_hour)
            end = energy_end if end is None else min(floor_hour(end), energy_end)
            if start >= end:
                raise HomeAssistantError(
                    translation_domain=DOMAIN, translation_key="empty_range"
                )
            dry_run = dry_run or not self.write_enabled
            report = await self._rewrite(history, start, end, now, write=not dry_run)
            if not dry_run:
                last = await self._last_row()
                if last is not None:
                    self.state.total_chf = last.sum
                    self.state.last_hour = last.start
            return report

    # -- internals --------------------------------------------------------

    async def _integrity_check(self) -> datetime | None:
        rows = await self._rows()
        if not rows:
            return None
        broken = find_inconsistency(Decimal(0), rows)
        for previous, row in pairwise(rows):
            if row.start - previous.start != HOUR:
                gap = previous.start + HOUR
                broken = gap if broken is None else min(broken, gap)
                break
        return broken

    async def _calculate(
        self,
        history: ConfigHistory,
        start: datetime,
        end: datetime,
        now: datetime,
        estimates: dict[tuple[Quarter, Technology], Decimal],
        extra: set[datetime] | None = None,
    ) -> list[HourResult]:
        """Calculate from the start date on, plus the ``extra`` hours before it."""
        extra = {h for h in extra or () if start <= h < end}
        first = min(extra, default=max(start, self.start))
        first = max(first, LEGAL_START)
        if first >= end:
            return []
        energy = await self._energy(first, end, now)
        prices = await self._prices(first, end, history, estimates)
        results = CompensationCalculator(history, prices).calculate(energy)
        return [r for r in results if r.start >= self.start or r.start in extra]

    async def _append(
        self, history: ConfigHistory, last: StatRow, end: datetime, now: datetime
    ) -> None:
        start = last.start + HOUR
        estimates = {
            (Quarter.parse(q), history.at(Quarter.parse(q).first_day).technology): (
                Decimal(v)
            )
            for q, v in self._cache.data.journal.estimates.items()
        }
        values, extra = await self._copy_plan(start, end, {})
        results = await self._calculate(history, start, end, now, estimates, extra)
        values |= {r.start: r.compensation_chf for r in results}
        plan = plan_rewrite(last.sum, [], values, start, end)
        await self._write(plan)
        journal = self._cache.data.journal
        for summary in summarize(results):
            key = str(summary.quarter)
            info = journal.quarters.get(key, {})
            journal.quarters[key] = {
                "status": _worst(info.get("status"), summary.status.value),
                "rmp": _rmp_text(summary) or info.get("rmp"),
            }

    async def _rewrite(
        self,
        history: ConfigHistory,
        start: datetime,
        end: datetime,
        now: datetime,
        *,
        write: bool,
    ) -> WriteReport:
        rows = await self._rows()
        anchor = Decimal(0)
        existing: list[StatRow] = []
        for row in rows:
            if row.start < start:
                anchor = row.sum
            else:
                existing.append(row)
        values, extra = await self._copy_plan(
            start, end, {r.start: r.state for r in existing}
        )
        calc_start = max(Quarter.of(start).start, LEGAL_START)
        calc_start = min(calc_start, start)
        results = await self._calculate(history, calc_start, end, now, {}, extra)
        in_range = [r for r in results if r.start >= start]
        values |= {r.start: r.compensation_chf for r in in_range}
        plan = plan_rewrite(anchor, existing, values, start, end)
        changed = _changed(existing, plan.rows)
        if write and changed:
            await self._write(plan)
        if write:
            self._record_quarters(results)
        report = WriteReport(
            start=start,
            end=end,
            old_total=plan.old_total,
            new_total=plan.new_total,
            summaries=tuple(summarize(in_range)),
            written=write and changed,
            warnings=tuple(sorted({w.value for r in in_range for w in r.warnings})),
            notices=tuple(sorted({n.value for r in in_range for n in r.notices})),
        )
        if write:
            self.state.last_report = report
            if changed:
                self._cache.data.journal.last_difference = str(report.difference)
        return report

    def _record_quarters(self, results: Sequence[HourResult]) -> None:
        journal = self._cache.data.journal
        for summary in summarize(results):
            journal.quarters[str(summary.quarter)] = {
                "status": summary.status.value,
                "rmp": _rmp_text(summary),
            }
        for quarter, estimate in _estimates(results).items():
            journal.estimates[str(quarter)] = str(estimate)
        open_keys = {str(q) for q in self.open_quarters()}
        journal.estimates = {
            q: v for q, v in journal.estimates.items() if q in open_keys
        }

    async def _write(self, plan: RewritePlan) -> None:
        if not plan.rows:
            return
        async_add_external_statistics(
            self.hass,
            self.metadata,
            [
                StatisticData(start=r.start, state=float(r.state), sum=float(r.sum))
                for r in plan.rows
            ],
        )
        expected = plan.rows[-1]
        for _attempt in range(VERIFY_ATTEMPTS):
            await get_instance(self.hass).async_block_till_done()
            last = await self._last_row()
            if (
                last is not None
                and last.start == expected.start
                and abs(last.sum - expected.sum) <= TOLERANCE
            ):
                journal = self._cache.data.journal
                journal.last_write = datetime.now(UTC)
                LOGGER.debug(
                    "Wrote %d rows from %s, total %s CHF",
                    len(plan.rows),
                    plan.rows[0].start,
                    expected.sum,
                )
                return
        self.mark_dirty(plan.rows[0].start)
        raise StatisticWriteError(
            translation_domain=DOMAIN,
            translation_key="write_not_verified",
            translation_placeholders={"statistic_id": self.statistic_id},
        )


def _rmp_text(summary: QuarterSummary) -> str | None:
    return None if summary.rmp_chf_kwh is None else str(summary.rmp_chf_kwh)


def _changed(existing: Iterable[StatRow], planned: Iterable[StatRow]) -> bool:
    old = {r.start: r for r in existing}
    for row in planned:
        current = old.get(row.start)
        if (
            current is None
            or abs(current.state - row.state) > TOLERANCE
            or abs(current.sum - row.sum) > TOLERANCE
        ):
            return True
    return False


def _estimates(results: Iterable[HourResult]) -> dict[Quarter, Decimal]:
    """Energy-weighted spot price of quarters without published RMP."""
    weighted: dict[Quarter, Decimal] = defaultdict(Decimal)
    energy: dict[Quarter, Decimal] = defaultdict(Decimal)
    for result in results:
        if result.spot_chf_kwh is None or result.rmp_chf_kwh is not None:
            continue
        weighted[result.quarter] += result.energy_kwh * result.spot_chf_kwh
        energy[result.quarter] += result.energy_kwh
    return {q: weighted[q] / energy[q] for q in weighted if energy[q] > 0}

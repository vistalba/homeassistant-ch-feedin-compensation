"""Data update coordinator: price sources, statistic sync, entity data."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from ch_feedin_compensation import (
    BillingMode,
    CompensationCalculator,
    ConfigHistory,
    ConfigSnapshot,
    FeedinError,
    HourEnergy,
    HourResult,
    LegalNotice,
    PriceData,
    Quarter,
    ReferencePrice,
    RuleDecision,
    SourceAuthenticationError,
    SpotPrice,
    Technology,
    effective_minimum_chf_kwh,
    select_rule,
)
from ch_feedin_compensation.sources import (
    BfeReferencePriceClient,
    EcbFxClient,
    EnergyChartsClient,
    EntsoeClient,
    FallbackFxSource,
    FallbackSpotSource,
    FxTable,
    SnbRssFxClient,
)
from ch_feedin_compensation.sources.fx import SOURCE_SNB
from ch_feedin_compensation.timeutil import (
    floor_hour,
    iter_hours,
    local_date,
    local_midnight_utc,
)
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.recorder import get_instance
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import (
    CONF_DEMO_MODE,
    CONF_ENERGY_ENTITY,
    CONF_ENTSOE_TOKEN,
    CONF_HISTORY,
    CONF_PREVIOUS_STATISTIC,
    CONF_PRICE_ENTITY,
    CONF_START_DATE,
    DEFAULT_START_DATE,
    DOMAIN,
    LOGGER,
    RMP_DAILY_INTERVAL,
    RMP_PUBLICATION_WINDOW_DAYS,
    SPOT_LOOKAHEAD,
)
from .engine import CompensationEngine, StatisticWriteError
from .store import CacheStore

if TYPE_CHECKING:
    from . import FeedinConfigEntry

FX_LOOKBACK = timedelta(days=14)
SPOT_RETENTION = timedelta(days=120)

NOTICE_ISSUES: dict[LegalNotice, ir.IssueSeverity] = {
    LegalNotice.NO_SMART_METER_AFTER_TRANSITION: ir.IssueSeverity.WARNING,
    LegalNotice.NEW_PLANT_WITHOUT_SMART_METER: ir.IssueSeverity.WARNING,
    LegalNotice.LARGE_PLANT_NO_MINIMUM: ir.IssueSeverity.WARNING,
}


def history_from_options(options: dict[str, Any]) -> ConfigHistory:
    """Build the configuration history stored in the entry options."""
    return ConfigHistory.of(
        ConfigSnapshot.from_dict(item) for item in options[CONF_HISTORY]
    )


@dataclass(slots=True)
class FeedinData:
    """Data provided to the entities."""

    now: HourResult | None
    decision: RuleDecision
    config: ConfigSnapshot
    minimum_chf_kwh: Decimal
    latest_quarter: Quarter | None
    latest_rmp: ReferencePrice | None
    spot_now: SpotPrice | None
    spot_now_chf_kwh: Decimal | None
    total_chf: Decimal | None
    last_write: datetime | None
    demo_mode: bool = False
    start_date: date | None = None
    errors: dict[str, str] = field(default_factory=dict)


class _AuthTrackingEntsoe:
    """ENTSO-E client remembering authentication failures."""

    def __init__(self, client: EntsoeClient) -> None:
        self._client = client
        self.name = client.name
        self.auth_failed = False

    async def fetch(self, start: datetime, end: datetime) -> list[SpotPrice]:
        try:
            prices = await self._client.fetch(start, end)
        except SourceAuthenticationError:
            self.auth_failed = True
            raise
        self.auth_failed = False
        return prices


class FeedinCoordinator(DataUpdateCoordinator[FeedinData]):
    """Fetch prices, keep the statistic in sync and provide entity data."""

    config_entry: FeedinConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: FeedinConfigEntry, cache: CacheStore
    ) -> None:
        """Initialise the coordinator (refreshed by a time listener)."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title}",
            update_interval=None,
            always_update=False,
        )
        self.cache = cache
        session = async_get_clientsession(hass)
        self._rmp_client = BfeReferencePriceClient(session)
        if cache.data.rmp.url:
            self._rmp_client.url = cache.data.rmp.url
        self._entsoe: _AuthTrackingEntsoe | None = None
        spot_sources: list[Any] = []
        if token := entry.data.get(CONF_ENTSOE_TOKEN):
            self._entsoe = _AuthTrackingEntsoe(EntsoeClient(session, token))
            spot_sources.append(self._entsoe)
        spot_sources.append(EnergyChartsClient(session))
        self._spot_source = FallbackSpotSource(spot_sources)
        self._fx_source = FallbackFxSource(
            [SnbRssFxClient(session), EcbFxClient(session)]
        )
        self.errors: dict[str, str] = {}
        self.history = history_from_options(dict(entry.options))
        self.engine = CompensationEngine(
            hass,
            entry.entry_id,
            entry.title,
            entry.data[CONF_ENERGY_ENTITY],
            cache,
            self.async_price_data,
            start=local_midnight_utc(
                date.fromisoformat(
                    entry.options.get(CONF_START_DATE, DEFAULT_START_DATE)
                )
            ),
            write_enabled=not entry.options.get(CONF_DEMO_MODE, False),
            previous_statistic=entry.options.get(CONF_PREVIOUS_STATISTIC),
        )
        self._force_rmp = False

    # -- price sources ----------------------------------------------------

    def _rmp_due(self, now: datetime) -> bool:
        checked = self.cache.data.rmp.checked
        if self._force_rmp or checked is None:
            return True
        today = local_date(now)
        current = Quarter.of_date(today)
        technologies = {s.technology for s in self.history.snapshots}
        previous_missing = any(
            (current.previous(), tech) not in self.cache.data.rmp.prices
            for tech in technologies
        )
        in_window = (today - current.first_day).days < RMP_PUBLICATION_WINDOW_DAYS
        if in_window and previous_missing:
            return now - checked >= timedelta(minutes=50)
        return now - checked >= RMP_DAILY_INTERVAL

    async def _async_update_rmp(self, now: datetime) -> None:
        rmp = self.cache.data.rmp
        if self._force_rmp:
            await self._rmp_client.resolve_url()
        try:
            result = await self._rmp_client.fetch(
                None if self._force_rmp else rmp.etag,
                None if self._force_rmp else rmp.last_modified,
            )
        except FeedinError as err:
            self.errors["reference_prices"] = str(err)
            LOGGER.warning("Reference prices unavailable: %s", err)
            return
        finally:
            self._force_rmp = False
        self.errors.pop("reference_prices", None)
        rmp.checked = now
        rmp.url = result.url
        if result.prices is None:
            return
        rmp.etag = result.etag
        rmp.last_modified = result.last_modified
        if result.prices != rmp.prices:
            rmp.prices = result.prices
            rmp.changed = now

    def reference_prices(self) -> dict[tuple[Quarter, Technology], ReferencePrice]:
        """Return BFE prices, completed by manually entered ones."""
        prices = dict(self.cache.data.rmp.prices)
        technologies = {s.technology for s in self.history.snapshots}
        for key, value in self.cache.data.manual_rmp.items():
            quarter = Quarter.parse(key)
            for tech in technologies:
                prices.setdefault((quarter, tech), ReferencePrice(quarter, tech, value))
        return prices

    def _needs_spot(self, start: datetime, end: datetime) -> bool:
        first, last = local_date(start), local_date(end - timedelta(seconds=1))
        day = first
        while day <= last:
            if select_rule(day, self.history.at(day)).rule.uses_spot:
                return True
            day += timedelta(days=1)
        return False

    async def _async_ensure_spot(self, start: datetime, end: datetime) -> None:
        cache = self.cache.data
        missing = [h for h in iter_hours(start, end) if not self._has_spot(h)]
        if not missing:
            return
        try:
            prices = await self._spot_source.fetch(
                missing[0], missing[-1] + timedelta(hours=1)
            )
        except FeedinError as err:
            self.errors["spot"] = str(err)
            LOGGER.warning("Spot prices unavailable: %s", err)
        else:
            self.errors.pop("spot", None)
            for price in prices:
                cache.spot[price.start] = price
        if self._entsoe is not None and self._entsoe.auth_failed:
            self.config_entry.async_start_reauth(self.hass)
        await self._async_ensure_fx(local_date(start), local_date(end))

    def _has_spot(self, hour: datetime) -> bool:
        spot = self.cache.data.spot
        if hour in spot:
            return True
        return all(hour + timedelta(minutes=m) in spot for m in (0, 15, 30, 45))

    async def _async_ensure_fx(self, first: date, last: date) -> None:
        cache = self.cache.data
        table = FxTable(cache.fx.values())
        today = local_date(dt_util.utcnow())
        last = min(last, today)
        if table.rate_for(first) is not None and table.is_final_for(last):
            return
        try:
            rates = await self._fx_source.fetch(first - timedelta(days=7), last)
        except FeedinError as err:
            self.errors["fx"] = str(err)
            LOGGER.warning("Exchange rates unavailable: %s", err)
            return
        self.errors.pop("fx", None)
        for rate in rates:
            current = cache.fx.get(rate.day)
            if (
                current is None
                or current.source != SOURCE_SNB
                or rate.source == SOURCE_SNB
            ):
                cache.fx[rate.day] = rate

    async def _custom_prices(
        self, start: datetime, end: datetime
    ) -> dict[datetime, Decimal]:
        entity = self.config_entry.options.get(CONF_PRICE_ENTITY)
        if not entity or not any(
            s.billing_mode is BillingMode.CUSTOM_ENTITY for s in self.history.snapshots
        ):
            return {}
        result = await get_instance(self.hass).async_add_executor_job(
            statistics_during_period,
            self.hass,
            start,
            end,
            {entity},
            "hour",
            None,
            {"mean"},
        )
        return {
            dt_util.utc_from_timestamp(row["start"]): Decimal(str(row["mean"]))
            for row in result.get(entity, [])
            if row.get("mean") is not None
        }

    async def async_price_data(
        self,
        start: datetime,
        end: datetime,
        history: ConfigHistory,
        estimates: dict[tuple[Quarter, Technology], Decimal],
    ) -> PriceData:
        """Return all prices needed to calculate ``[start, end)``."""
        if self._needs_spot(start, end):
            await self._async_ensure_spot(start, end)
        spot = {s: p for s, p in self.cache.data.spot.items() if start <= s < end}
        return PriceData(
            rmp=self.reference_prices(),
            spot=spot,
            fx=FxTable(self.cache.data.fx.values()),
            custom_prices=await self._custom_prices(start, end),
            rmp_estimates=estimates,
        )

    def _prune(self, now: datetime) -> None:
        cache = self.cache.data
        keep_from = now - SPOT_RETENTION
        for quarter in self.engine.open_quarters()[:1]:
            keep_from = min(keep_from, quarter.start)
        cache.spot = {s: p for s, p in cache.spot.items() if s >= keep_from}

    # -- update -----------------------------------------------------------

    async def async_force_reference_prices(self) -> None:
        """Download the reference prices unconditionally and recalculate."""
        self._force_rmp = True
        await self.async_refresh()

    async def _async_update_data(self) -> FeedinData:
        now = dt_util.utcnow()
        if self._rmp_due(now):
            await self._async_update_rmp(now)
        self.engine.check_reference_prices(
            self.history,
            {key: price.chf_per_kwh for key, price in self.reference_prices().items()},
        )
        hour = floor_hour(now)
        if self._needs_spot(hour, hour + SPOT_LOOKAHEAD):
            await self._async_ensure_spot(
                hour - timedelta(days=1), hour + SPOT_LOOKAHEAD
            )
        try:
            await self.engine.async_sync(self.history, now)
        except StatisticWriteError as err:
            self.errors["statistic"] = str(err)
            LOGGER.error("Writing the compensation statistic failed: %s", err)
        else:
            self.errors.pop("statistic", None)
        self._update_issues(now)
        self._prune(now)
        await self.cache.async_save()
        return await self._build_data(now)

    async def _build_data(self, now: datetime) -> FeedinData:
        hour = floor_hour(now)
        today = local_date(now)
        config = self.history.at(today)
        decision = select_rule(today, config)
        prices = await self.async_price_data(
            hour, hour + timedelta(hours=1), self.history, self._estimates()
        )
        result = CompensationCalculator(self.history, prices).calculate(
            [HourEnergy(hour, Decimal(1))]
        )[0]
        published = [
            price
            for (_, tech), price in self.cache.data.rmp.prices.items()
            if tech is config.technology
        ]
        latest = max(published, key=lambda p: p.quarter) if published else None
        spot_now = self.cache.data.spot.get(
            now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0)
        ) or self.cache.data.spot.get(hour)
        spot_chf = None
        if spot_now is not None and (
            rate := FxTable(self.cache.data.fx.values()).rate_for(today)
        ):
            spot_chf = spot_now.eur_per_mwh * rate.chf_per_eur / Decimal(1000)
        return FeedinData(
            now=result,
            decision=decision,
            config=config,
            minimum_chf_kwh=effective_minimum_chf_kwh(config),
            latest_quarter=latest.quarter if latest else None,
            latest_rmp=latest,
            spot_now=spot_now,
            spot_now_chf_kwh=spot_chf,
            total_chf=self.engine.state.total_chf,
            last_write=None
            if not self.engine.write_enabled
            else self.cache.data.journal.last_write,
            demo_mode=not self.engine.write_enabled,
            start_date=local_date(self.engine.start),
            errors=dict(self.errors),
        )

    def _estimates(self) -> dict[tuple[Quarter, Technology], Decimal]:
        result: dict[tuple[Quarter, Technology], Decimal] = {}
        for key, value in self.cache.data.journal.estimates.items():
            quarter = Quarter.parse(key)
            tech = self.history.at(quarter.first_day).technology
            result[(quarter, tech)] = Decimal(value)
        return result

    def _update_issues(self, now: datetime) -> None:
        entry = self.config_entry
        decision = select_rule(local_date(now), self.history.at(local_date(now)))
        for notice, severity in NOTICE_ISSUES.items():
            issue_id = f"{notice.value}_{entry.entry_id}"
            if notice in decision.notices:
                ir.async_create_issue(
                    self.hass,
                    DOMAIN,
                    issue_id,
                    is_fixable=False,
                    severity=severity,
                    translation_key=notice.value,
                    translation_placeholders={"title": entry.title},
                )
            else:
                ir.async_delete_issue(self.hass, DOMAIN, issue_id)
        issue_id = f"energy_statistic_missing_{entry.entry_id}"
        if self.engine.state.energy_missing:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                issue_id,
                is_fixable=False,
                severity=ir.IssueSeverity.ERROR,
                translation_key="energy_statistic_missing",
                translation_placeholders={
                    "title": entry.title,
                    "entity": self.engine.energy_entity,
                },
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)

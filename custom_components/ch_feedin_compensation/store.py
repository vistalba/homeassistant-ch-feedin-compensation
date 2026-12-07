"""Persistent cache for prices and the backfill journal."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from ch_feedin_compensation import (
    FxRate,
    Quarter,
    ReferencePrice,
    SpotPrice,
    Technology,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DOMAIN, STORAGE_VERSION

type RmpTable = dict[tuple[Quarter, Technology], ReferencePrice]


@dataclass
class RmpCache:
    """Last downloaded BFE table with HTTP validators."""

    prices: RmpTable = field(default_factory=dict)
    etag: str | None = None
    last_modified: str | None = None
    url: str | None = None
    checked: datetime | None = None
    changed: datetime | None = None


@dataclass
class Journal:
    """Bookkeeping of the statistic writer."""

    quarters: dict[str, dict[str, str | None]] = field(default_factory=dict)
    """Per quarter: worst price status written and the RMP used (CHF/MWh)."""
    dirty_from: datetime | None = None
    """Recompute from this hour on at the next run."""
    last_daily: date | None = None
    last_write: datetime | None = None
    last_difference: str | None = None
    estimates: dict[str, str] = field(default_factory=dict)
    """Quarter -> estimated RMP (CHF/kWh) from the last full recalculation."""
    start: datetime | None = None
    """Start hour the statistic was last written with."""
    previous: str | None = None
    """Previous statistic the hours before the start were copied from."""
    energy: str | None = None
    """Energy statistic the hours from the start were calculated from."""
    hand_back: dict[str, str] = field(default_factory=dict)
    """Last hand-back: target statistic and the hour Home Assistant resumed."""
    """Last hand-back: target statistic and the hour Home Assistant resumed."""


@dataclass
class CacheData:
    """Everything persisted per config entry."""

    rmp: RmpCache = field(default_factory=RmpCache)
    manual_rmp: dict[str, Decimal] = field(default_factory=dict)
    """Quarter string -> CHF/MWh entered with the set_reference_price action."""
    spot: dict[datetime, SpotPrice] = field(default_factory=dict)
    fx: dict[date, FxRate] = field(default_factory=dict)
    journal: Journal = field(default_factory=Journal)


def _dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _d(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def _iso(value: datetime | date | None) -> str | None:
    return value.isoformat() if value else None


def serialize(data: CacheData) -> dict[str, Any]:
    """Convert the cache to JSON-compatible data."""
    return {
        "rmp": {
            "etag": data.rmp.etag,
            "last_modified": data.rmp.last_modified,
            "url": data.rmp.url,
            "checked": _iso(data.rmp.checked),
            "changed": _iso(data.rmp.changed),
            "prices": [
                {
                    "q": str(p.quarter),
                    "t": p.technology.value,
                    "p": str(p.chf_per_mwh),
                    "v": None if p.volume_mwh is None else str(p.volume_mwh),
                }
                for p in data.rmp.prices.values()
            ],
        },
        "manual_rmp": {q: str(v) for q, v in data.manual_rmp.items()},
        "spot": [
            [p.start.isoformat(), p.minutes, str(p.eur_per_mwh)]
            for p in sorted(data.spot.values(), key=lambda p: p.start)
        ],
        "fx": [
            [r.day.isoformat(), str(r.chf_per_eur), r.source]
            for r in sorted(data.fx.values(), key=lambda r: r.day)
        ],
        "journal": {
            "quarters": data.journal.quarters,
            "dirty_from": _iso(data.journal.dirty_from),
            "last_daily": _iso(data.journal.last_daily),
            "last_write": _iso(data.journal.last_write),
            "last_difference": data.journal.last_difference,
            "estimates": data.journal.estimates,
            "start": _iso(data.journal.start),
            "previous": data.journal.previous,
            "energy": data.journal.energy,
            "hand_back": data.journal.hand_back,
        },
    }


def deserialize(raw: dict[str, Any]) -> CacheData:
    """Restore the cache from stored data."""
    data = CacheData()
    rmp = raw.get("rmp") or {}
    for item in rmp.get("prices", []):
        price = ReferencePrice(
            Quarter.parse(item["q"]),
            Technology(item["t"]),
            Decimal(item["p"]),
            None if item.get("v") is None else Decimal(item["v"]),
        )
        data.rmp.prices[(price.quarter, price.technology)] = price
    data.rmp.etag = rmp.get("etag")
    data.rmp.last_modified = rmp.get("last_modified")
    data.rmp.url = rmp.get("url")
    data.rmp.checked = _dt(rmp.get("checked"))
    data.rmp.changed = _dt(rmp.get("changed"))
    data.manual_rmp = {q: Decimal(v) for q, v in raw.get("manual_rmp", {}).items()}
    for start, minutes, price in raw.get("spot", []):
        spot = SpotPrice(datetime.fromisoformat(start), int(minutes), Decimal(price))
        data.spot[spot.start] = spot
    for day, rate, source in raw.get("fx", []):
        fx = FxRate(date.fromisoformat(day), Decimal(rate), source)
        data.fx[fx.day] = fx
    journal = raw.get("journal") or {}
    data.journal = Journal(
        quarters=dict(journal.get("quarters", {})),
        dirty_from=_dt(journal.get("dirty_from")),
        last_daily=_d(journal.get("last_daily")),
        last_write=_dt(journal.get("last_write")),
        last_difference=journal.get("last_difference"),
        estimates=dict(journal.get("estimates", {})),
        start=_dt(journal.get("start")),
        previous=journal.get("previous"),
        energy=journal.get("energy"),
        hand_back=dict(journal.get("hand_back") or {}),
    )
    return data


class CacheStore:
    """Store wrapper for one config entry."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        """Initialise the store."""
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}", private=True
        )
        self.data = CacheData()

    async def async_load(self) -> CacheData:
        """Load stored data (empty cache if none)."""
        if (raw := await self._store.async_load()) is not None:
            self.data = deserialize(raw)
        return self.data

    async def async_save(self) -> None:
        """Persist the cache."""
        await self._store.async_save(serialize(self.data))

    async def async_remove(self) -> None:
        """Delete the stored file."""
        await self._store.async_remove()

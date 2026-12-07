"""Constants for the Swiss Feed-in Compensation integration."""

from __future__ import annotations

from datetime import timedelta
import logging
from typing import Final

DOMAIN: Final = "ch_feedin_compensation"
LOGGER = logging.getLogger(__package__)

# entry.data
CONF_ENERGY_ENTITY: Final = "energy_entity"
CONF_ENTSOE_TOKEN: Final = "entsoe_token"

# entry.options (general settings)
CONF_START_DATE: Final = "start_date"
CONF_DEMO_MODE: Final = "demo_mode"
CONF_PREVIOUS_STATISTIC: Final = "previous_statistic"
DEFAULT_START_DATE: Final = "2026-01-01"

# Configuration snapshot fields (entry.options["history"][n])
CONF_HISTORY: Final = "history"
CONF_VALID_FROM: Final = "valid_from"
CONF_TECHNOLOGY: Final = "technology"
CONF_CAPACITY_KWP: Final = "capacity_kwp"
CONF_SELF_CONSUMPTION: Final = "self_consumption"
CONF_COMMISSIONING_DATE: Final = "commissioning_date"
CONF_SMART_METER_SINCE: Final = "smart_meter_since"
CONF_MINIMUM_OVERRIDE_RP: Final = "minimum_override_rp"
CONF_BILLING_MODE: Final = "billing_mode"
CONF_FORCED_RULE: Final = "forced_rule"
CONF_FIXED_PRICE: Final = "fixed_price_chf_kwh"
CONF_PRICE_ENTITY: Final = "price_entity"
CONF_PROVISIONAL_PRICE: Final = "provisional_price"
CONF_PROVISIONAL_FIXED: Final = "provisional_fixed_chf_kwh"
CONF_PROVISIONAL_DIFFERENCE: Final = "provisional_difference"
CONF_NEGATIVE_SPOT: Final = "negative_spot"
CONF_SURCHARGE_RP: Final = "surcharge_rp"
CONF_VAT_RATE: Final = "vat_rate_percent"
CONF_VAT_LIABLE: Final = "vat_liable"

# Service fields
ATTR_CONFIG_ENTRY_ID: Final = "config_entry_id"
ATTR_START: Final = "start"
ATTR_STATISTIC_ID: Final = "statistic_id"
ATTR_END: Final = "end"
ATTR_DRY_RUN: Final = "dry_run"
ATTR_QUARTER: Final = "quarter"
ATTR_PRICE: Final = "price_chf_mwh"

SERVICE_BACKFILL: Final = "backfill"
SERVICE_HAND_BACK: Final = "hand_back"
SERVICE_REFRESH: Final = "refresh_reference_prices"
SERVICE_SET_REFERENCE_PRICE: Final = "set_reference_price"

STORAGE_VERSION: Final = 1

# Scheduling
UPDATE_MINUTE: Final = 12
"""Minute of every hour at which data is refreshed (energy stats are compiled)."""
RMP_PUBLICATION_WINDOW_DAYS: Final = 21
"""Calendar days after quarter end in which the RMP CSV is polled hourly."""
RMP_DAILY_INTERVAL: Final = timedelta(hours=24)
SPOT_LOOKAHEAD: Final = timedelta(days=2)

# Statistics
STATISTIC_UNIT: Final = "CHF"
SUM_TOLERANCE: Final = 1e-6

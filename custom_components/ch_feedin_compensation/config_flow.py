"""Config, options, reconfigure and reauth flows."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, timedelta
from typing import Any, Literal

import voluptuous as vol

from ch_feedin_compensation import (
    BillingMode,
    ConfigSnapshot,
    FeedinError,
    ForcedRule,
    NegativeSpotHandling,
    ProvisionalDifference,
    ProvisionalPrice,
    SourceAuthenticationError,
    Technology,
)
from ch_feedin_compensation.sources import EntsoeClient
from ch_feedin_compensation.timeutil import local_midnight_utc
from homeassistant.components.energy.data import (
    async_get_manager as async_get_energy_manager,
)
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    DateSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    StatisticSelector,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.util import dt as dt_util

from .const import (
    CONF_BILLING_MODE,
    CONF_CAPACITY_KWP,
    CONF_COMMISSIONING_DATE,
    CONF_DEMO_MODE,
    CONF_ENERGY_ENTITY,
    CONF_ENTSOE_TOKEN,
    CONF_FIXED_PRICE,
    CONF_FORCED_RULE,
    CONF_HISTORY,
    CONF_MINIMUM_OVERRIDE_RP,
    CONF_NEGATIVE_SPOT,
    CONF_PREVIOUS_STATISTIC,
    CONF_PRICE_ENTITY,
    CONF_PROVISIONAL_DIFFERENCE,
    CONF_PROVISIONAL_FIXED,
    CONF_PROVISIONAL_PRICE,
    CONF_SELF_CONSUMPTION,
    CONF_SMART_METER_SINCE,
    CONF_START_DATE,
    CONF_SURCHARGE_RP,
    CONF_TECHNOLOGY,
    CONF_VALID_FROM,
    CONF_VAT_RATE,
    DEFAULT_START_DATE,
    DOMAIN,
)
from .repairs import async_create_recalculate_issue

INITIAL_VALID_FROM = "2026-01-01"
PRICE_UNIT = "CHF/kWh"


def _select(options: list[str], key: str) -> SelectSelector:
    return SelectSelector(
        SelectSelectorConfig(
            options=options, translation_key=key, mode=SelectSelectorMode.DROPDOWN
        )
    )


def _number(
    minimum: float, maximum: float, step: float | Literal["any"], unit: str
) -> NumberSelector:
    return NumberSelector(
        NumberSelectorConfig(
            min=minimum,
            max=maximum,
            step=step,
            unit_of_measurement=unit,
            mode=NumberSelectorMode.BOX,
        )
    )


def _suggest(defaults: Mapping[str, Any], key: str) -> dict[str, Any]:
    value = defaults.get(key)
    return {} if value is None or value == "" else {"suggested_value": value}


def _optional(defaults: Mapping[str, Any], key: str) -> vol.Optional:
    return vol.Optional(key, description=_suggest(defaults, key))


def _required(defaults: Mapping[str, Any], key: str, default: Any) -> vol.Required:
    value = defaults.get(key)
    return vol.Required(key, default=default if value in (None, "") else value)


def plant_schema(defaults: Mapping[str, Any]) -> vol.Schema:
    """Return the schema of the plant step."""
    return vol.Schema(
        {
            _required(defaults, CONF_TECHNOLOGY, Technology.PHOTOVOLTAIC.value): (
                _select([t.value for t in Technology], CONF_TECHNOLOGY)
            ),
            _required(defaults, CONF_CAPACITY_KWP, 10): _number(
                0.1, 100000, 0.01, "kW / kWp"
            ),
            _required(defaults, CONF_SELF_CONSUMPTION, True): BooleanSelector(),
            _required(defaults, CONF_COMMISSIONING_DATE, "2020-01-01"): (
                DateSelector()
            ),
            _optional(defaults, CONF_SMART_METER_SINCE): DateSelector(),
        }
    )


def billing_schema(defaults: Mapping[str, Any]) -> vol.Schema:
    """Return the schema of the billing step."""
    return vol.Schema(
        {
            _required(defaults, CONF_BILLING_MODE, BillingMode.LEGAL.value): _select(
                [m.value for m in BillingMode], CONF_BILLING_MODE
            ),
            _required(defaults, CONF_SURCHARGE_RP, 0): _number(
                -100, 100, 0.001, "Rp./kWh"
            ),
            _optional(defaults, CONF_VAT_RATE): _number(0, 30, 0.1, "%"),
        }
    )


def legal_schema(defaults: Mapping[str, Any], *, with_token: bool) -> vol.Schema:
    """Return the schema of the legal billing step."""
    schema: dict[Any, Any] = {
        _required(defaults, CONF_FORCED_RULE, ForcedRule.AUTO.value): _select(
            [r.value for r in ForcedRule], CONF_FORCED_RULE
        ),
        _required(
            defaults, CONF_PROVISIONAL_PRICE, ProvisionalPrice.MINIMUM.value
        ): _select([p.value for p in ProvisionalPrice], CONF_PROVISIONAL_PRICE),
        _optional(defaults, CONF_PROVISIONAL_FIXED): _number(0, 5, "any", PRICE_UNIT),
        _required(
            defaults, CONF_PROVISIONAL_DIFFERENCE, ProvisionalDifference.ESTIMATE.value
        ): _select(
            [p.value for p in ProvisionalDifference], CONF_PROVISIONAL_DIFFERENCE
        ),
        _required(
            defaults, CONF_NEGATIVE_SPOT, NegativeSpotHandling.PASS_THROUGH.value
        ): _select([n.value for n in NegativeSpotHandling], CONF_NEGATIVE_SPOT),
        _optional(defaults, CONF_MINIMUM_OVERRIDE_RP): _number(
            0, 100, 0.001, "Rp./kWh"
        ),
    }
    if with_token:
        schema[_optional(defaults, CONF_ENTSOE_TOKEN)] = TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        )
    return vol.Schema(schema)


def settings_schema(defaults: Mapping[str, Any]) -> vol.Schema:
    """Return the schema of the general settings."""
    return vol.Schema(
        {
            _required(defaults, CONF_DEMO_MODE, True): BooleanSelector(),
            _required(defaults, CONF_START_DATE, DEFAULT_START_DATE): DateSelector(),
            _optional(defaults, CONF_PREVIOUS_STATISTIC): StatisticSelector(),
        }
    )


async def suggest_previous_statistic(hass: HomeAssistant, energy: str) -> str | None:
    """Return the compensation statistic the Energy dashboard uses for ``energy``."""
    manager = await async_get_energy_manager(hass)
    prefs: Mapping[str, Any] = manager.data or {}
    for source in prefs.get("energy_sources", []):
        if source.get("type") != "grid" or source.get("stat_energy_to") != energy:
            continue
        if stat := source.get("stat_compensation"):
            return str(stat)
        if (
            source.get("entity_energy_price_export")
            or source.get("number_energy_price_export") is not None
        ):
            # Statistic of the cost sensor the Energy integration creates.
            return f"{energy}_compensation"
    return None


FIXED_SCHEMA = vol.Schema(
    {vol.Required(CONF_FIXED_PRICE): _number(0, 5, "any", PRICE_UNIT)}
)
PRICE_ENTITY_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_PRICE_ENTITY): EntitySelector(
            EntitySelectorConfig(domain="sensor")
        )
    }
)
TOKEN_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_ENTSOE_TOKEN): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        )
    }
)


def energy_selector() -> EntitySelector:
    """Return the selector of the fed-in energy sensor."""
    return EntitySelector(
        EntitySelectorConfig(domain="sensor", device_class=SensorDeviceClass.ENERGY)
    )


def snapshot_dict(values: Mapping[str, Any]) -> dict[str, Any]:
    """Normalise collected flow values into a configuration snapshot."""
    data = {k: v for k, v in values.items() if v not in (None, "")}
    mode = BillingMode(data.get(CONF_BILLING_MODE, BillingMode.LEGAL))
    if mode is not BillingMode.CUSTOM_FIXED:
        data.pop(CONF_FIXED_PRICE, None)
    return ConfigSnapshot.from_dict(data).as_dict()


async def validate_token(hass: HomeAssistant, token: str) -> str | None:
    """Return an error key if the ENTSO-E token does not work."""
    client = EntsoeClient(async_get_clientsession(hass), token)
    end = local_midnight_utc(dt_util.now().date())
    try:
        await client.fetch(end - timedelta(days=1), end)
    except SourceAuthenticationError:
        return "invalid_auth"
    except FeedinError:
        return "cannot_connect"
    return None


def _valid_plant(values: Mapping[str, Any]) -> dict[str, str]:
    errors: dict[str, str] = {}
    commissioning = values.get(CONF_COMMISSIONING_DATE)
    smart_meter = values.get(CONF_SMART_METER_SINCE)
    if commissioning and date.fromisoformat(commissioning) > dt_util.now().date():
        errors[CONF_COMMISSIONING_DATE] = "date_in_future"
    if smart_meter and commissioning and smart_meter < commissioning:
        errors[CONF_SMART_METER_SINCE] = "smart_meter_before_commissioning"
    return errors


class FeedinConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up a plant."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialise the flow."""
        self._data: dict[str, Any] = {}
        self._values: dict[str, Any] = {}
        self._settings: dict[str, Any] = {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> FeedinOptionsFlow:
        """Return the options flow."""
        return FeedinOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Name the plant and pick the fed-in energy sensor."""
        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_ENERGY_ENTITY])
            self._abort_if_unique_id_configured()
            self._data = dict(user_input)
            return await self.async_step_plant()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_NAME): TextSelector(),
                    vol.Required(CONF_ENERGY_ENTITY): energy_selector(),
                }
            ),
        )

    async def async_step_plant(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Describe the plant."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _valid_plant(user_input)
            if not errors:
                self._values.update(user_input)
                return await self.async_step_billing()
        return self.async_show_form(
            step_id="plant",
            data_schema=plant_schema(user_input or {}),
            errors=errors,
        )

    async def async_step_billing(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose how the utility pays."""
        if user_input is not None:
            self._values.update(user_input)
            mode = BillingMode(user_input[CONF_BILLING_MODE])
            if mode is BillingMode.CUSTOM_FIXED:
                return await self.async_step_fixed()
            if mode is BillingMode.CUSTOM_ENTITY:
                return await self.async_step_price_entity()
            return await self.async_step_legal()
        return self.async_show_form(step_id="billing", data_schema=billing_schema({}))

    async def async_step_legal(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Options of the legal billing mode."""
        errors: dict[str, str] = {}
        if user_input is not None:
            token = user_input.pop(CONF_ENTSOE_TOKEN, None)
            if token and (error := await validate_token(self.hass, token)):
                errors[CONF_ENTSOE_TOKEN] = error
            else:
                if token:
                    self._data[CONF_ENTSOE_TOKEN] = token
                self._values.update(user_input)
                return await self.async_step_settings()
        return self.async_show_form(
            step_id="legal",
            data_schema=legal_schema(user_input or {}, with_token=True),
            errors=errors,
        )

    async def async_step_fixed(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the fixed price agreed with the utility."""
        if user_input is not None:
            self._values.update(user_input)
            return await self.async_step_settings()
        return self.async_show_form(step_id="fixed", data_schema=FIXED_SCHEMA)

    async def async_step_price_entity(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Price taken from another sensor."""
        if user_input is not None:
            self._data[CONF_PRICE_ENTITY] = user_input[CONF_PRICE_ENTITY]
            return await self.async_step_settings()
        return self.async_show_form(
            step_id="price_entity", data_schema=PRICE_ENTITY_SCHEMA
        )

    async def async_step_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Demo mode, start date and previous statistic."""
        if user_input is None:
            defaults: dict[str, Any] = {}
            if previous := await suggest_previous_statistic(
                self.hass, self._data[CONF_ENERGY_ENTITY]
            ):
                defaults[CONF_PREVIOUS_STATISTIC] = previous
            return self.async_show_form(
                step_id="settings", data_schema=settings_schema(defaults)
            )
        self._settings = user_input
        return self._create()

    def _create(self) -> ConfigFlowResult:
        snapshot = snapshot_dict({**self._values, CONF_VALID_FROM: INITIAL_VALID_FROM})
        options: dict[str, Any] = {**self._settings, CONF_HISTORY: [snapshot]}
        if price_entity := self._data.pop(CONF_PRICE_ENTITY, None):
            options[CONF_PRICE_ENTITY] = price_entity
        title = self._data.pop(CONF_NAME)
        return self.async_create_entry(title=title, data=self._data, options=options)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the energy sensor or the ENTSO-E token."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            token = user_input.get(CONF_ENTSOE_TOKEN)
            if token and (error := await validate_token(self.hass, token)):
                errors[CONF_ENTSOE_TOKEN] = error
            else:
                await self.async_set_unique_id(user_input[CONF_ENERGY_ENTITY])
                if user_input[CONF_ENERGY_ENTITY] != entry.unique_id:
                    self._abort_if_unique_id_configured()
                data = {CONF_ENERGY_ENTITY: user_input[CONF_ENERGY_ENTITY]}
                if token:
                    data[CONF_ENTSOE_TOKEN] = token
                return self.async_update_reload_and_abort(
                    entry, unique_id=data[CONF_ENERGY_ENTITY], data=data
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_ENERGY_ENTITY, default=entry.data[CONF_ENERGY_ENTITY]
                    ): energy_selector(),
                    _optional(entry.data, CONF_ENTSOE_TOKEN): TextSelector(
                        TextSelectorConfig(type=TextSelectorType.PASSWORD)
                    ),
                }
            ),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Start reauthentication after the ENTSO-E token was rejected."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new ENTSO-E token."""
        errors: dict[str, str] = {}
        if user_input is not None:
            token = user_input[CONF_ENTSOE_TOKEN]
            if error := await validate_token(self.hass, token):
                errors["base"] = error
            else:
                return self.async_update_reload_and_abort(
                    self._get_reauth_entry(),
                    data_updates={CONF_ENTSOE_TOKEN: token},
                )
        return self.async_show_form(
            step_id="reauth_confirm", data_schema=TOKEN_SCHEMA, errors=errors
        )


class FeedinOptionsFlow(OptionsFlowWithReload):
    """Change the plant or billing from a given day on (new history snapshot)."""

    def __init__(self) -> None:
        """Initialise the flow."""
        self._values: dict[str, Any] = {}
        self._price_entity: str | None = None

    @property
    def _current(self) -> dict[str, Any]:
        history: list[dict[str, Any]] = self.config_entry.options[CONF_HISTORY]
        return max(history, key=lambda s: s[CONF_VALID_FROM])

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose what to change."""
        return self.async_show_menu(step_id="init", menu_options=["change", "settings"])

    async def async_step_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Start date and demo mode."""
        if user_input is not None:
            # A changed start date is applied to the integration's own
            # statistic at the next update (engine compares the stored start).
            options = {**self.config_entry.options, **user_input}
            if CONF_PREVIOUS_STATISTIC not in user_input:
                options.pop(CONF_PREVIOUS_STATISTIC, None)
            return self.async_create_entry(data=options)
        return self.async_show_form(
            step_id="settings",
            data_schema=settings_schema(self.config_entry.options),
        )

    async def async_step_change(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Valid-from date and plant data."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _valid_plant(user_input)
            if not errors:
                self._values.update(user_input)
                return await self.async_step_billing()
        defaults = user_input or {
            **self._current,
            CONF_VALID_FROM: dt_util.now().date().isoformat(),
        }
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_VALID_FROM, default=defaults[CONF_VALID_FROM]
                ): DateSelector()
            }
        ).extend(plant_schema(defaults).schema)
        return self.async_show_form(step_id="change", data_schema=schema, errors=errors)

    async def async_step_billing(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Billing mode."""
        if user_input is not None:
            self._values.update(user_input)
            mode = BillingMode(user_input[CONF_BILLING_MODE])
            if mode is BillingMode.CUSTOM_FIXED:
                return await self.async_step_fixed()
            if mode is BillingMode.CUSTOM_ENTITY:
                return await self.async_step_price_entity()
            return await self.async_step_legal()
        return self.async_show_form(
            step_id="billing", data_schema=billing_schema(self._current)
        )

    async def async_step_legal(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Legal billing options."""
        if user_input is not None:
            self._values.update(user_input)
            return await self._async_save()
        return self.async_show_form(
            step_id="legal", data_schema=legal_schema(self._current, with_token=False)
        )

    async def async_step_fixed(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the fixed price."""
        if user_input is not None:
            self._values.update(user_input)
            return await self._async_save()
        return self.async_show_form(
            step_id="fixed",
            data_schema=self.add_suggested_values_to_schema(
                FIXED_SCHEMA, self._current
            ),
        )

    async def async_step_price_entity(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Price sensor."""
        if user_input is not None:
            self._price_entity = user_input[CONF_PRICE_ENTITY]
            return await self._async_save()
        return self.async_show_form(
            step_id="price_entity",
            data_schema=self.add_suggested_values_to_schema(
                PRICE_ENTITY_SCHEMA, self.config_entry.options
            ),
        )

    async def _async_save(self) -> ConfigFlowResult:
        snapshot = snapshot_dict(self._values)
        history = [
            s
            for s in self.config_entry.options[CONF_HISTORY]
            if s[CONF_VALID_FROM] != snapshot[CONF_VALID_FROM]
        ]
        history.append(snapshot)
        history.sort(key=lambda s: s[CONF_VALID_FROM])
        options: dict[str, Any] = {**self.config_entry.options, CONF_HISTORY: history}
        price_entity = self._price_entity or self.config_entry.options.get(
            CONF_PRICE_ENTITY
        )
        if price_entity:
            options[CONF_PRICE_ENTITY] = price_entity
        valid_from = date.fromisoformat(snapshot[CONF_VALID_FROM])
        if valid_from < dt_util.now().date():
            # Values changed from a past day on: offer a recalculation (FR-3.5.x).
            async_create_recalculate_issue(
                self.hass, self.config_entry, snapshot[CONF_VALID_FROM]
            )
        return self.async_create_entry(data=options)

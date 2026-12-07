<img src="custom_components/ch_feedin_compensation/brand/icon.png" alt="" width="96" align="right">

# Swiss Feed-in Compensation for Home Assistant

> **Work in progress** – alpha, not yet released.

Shows the correct Swiss feed-in compensation (Einspeisevergütung / rétribution de l'injection) in CHF in the Home Assistant **Energy dashboard** and corrects past periods automatically once the Swiss Federal Office of Energy (BFE) publishes the quarterly reference market price (RMP).

**→ [User guide](docs/user-guide.md)**: every setting explained, Energy dashboard setup with screenshots, effect on your statistics.

**Safe by design:** the integration never changes your Energy dashboard configuration or the statistics of other sensors. It writes only its own statistic, and not even that in **demo mode** (default for new plants). Before the configurable **start date**, its statistic is a 1:1 copy of the compensation your dashboard shows today.

Calculation logic, price sources and legal rules live in the client library [`ch-feedin-compensation`](https://github.com/vistalba/ch-feedin-compensation). The functional specification is in [`docs/FSD-ch_feedin_compensation.md`](docs/FSD-ch_feedin_compensation.md).

## What it does

| Period | Rule (selected automatically per day) | Legal basis |
|---|---|---|
| before 2026 | no calculation (0) | – |
| 2026 | max(RMP of the quarter, minimum) | Art. 15 EnG, Art. 12 EnV |
| 2027, plant commissioned before 2027 without smart meter | as 2026 (transition), ends on the smart-meter installation day | Art. 80c EnV |
| from 2027 otherwise | day-ahead spot price CH × SNB EUR/CHF + max(0, minimum − RMP) | Art. 12/12a EnV |

Minimum compensation: PV < 30 kW 6 Rp./kWh; PV ≥ 30 kW with self-consumption 180/P Rp./kWh; without self-consumption 6.2 Rp./kWh; hydro < 150 kW 12 Rp./kWh; ≥ 150 kW, wind and biomass none.

* Until the RMP of a quarter is published, hours are booked **provisionally** (default: minimum; options: last RMP, fixed value). From 2027 the difference amount is **estimated** from the spot prices.
* After publication (by the 10th working day after quarter end), all hours of the quarter are **recalculated and rewritten automatically**; the energy dashboard shows the corrected values.
* Alternatively: a fixed price or a price taken from another sensor (surcharges and VAT supported).

## Data sources

| Data | Source |
|---|---|
| Reference market prices | BFE open data (`ogd60_rmp_quartalspreise.csv`), conditional download |
| Day-ahead spot price CH | ENTSO-E Transparency Platform (optional token), fallback Energy-Charts (CC BY 4.0) |
| EUR/CHF | SNB daily rates (RSS), fallback ECB reference rate |

## Exchange rates (from 2027)

Exchange rates are only needed for the spot rule, i.e. from 2027 (or with the expert option *Always spot price*). Until the end of 2026 no exchange rate is used.

**Legal rule** (Art. 12 para. 1 EnV): the spot price in EUR/MWh is converted with the SNB daily rate of the delivery day. On weekends and bank holidays the SNB publishes no rate; the rate of the last working day applies.

**Sources**

| Source | Rate | Availability | Use |
|---|---|---|---|
| SNB RSS feed | 11:00 rates | last 7 working days | primary, legally required |
| ECB reference rate | 14:15 rates | full history | fallback only for days without a stored SNB rate |

The integration stores every SNB rate it receives, so the 7-day window of the feed is not a limit in normal operation. The ECB fallback is only used if

* Home Assistant was offline for more than about 9 days, or
* hours before the installation are calculated (initial calculation, `backfill` action).

Hours priced with an ECB rate carry the warning `fx_substitute`; the price sensor shows the source in the attribute `fx_source`. Until the rate of the delivery day is published (weekends, mornings before 11:00) the last rate is used provisionally (`fx_provisional`) and corrected by the daily recalculation.

**Size of the difference**: in a sample of 7 working days (26 Nov – 4 Dec 2026) SNB and ECB differed by 0.07 % on average and 0.34 % at most. At a spot price of 8 Rp./kWh that is at most about 0.03 Rp./kWh, i.e. a few centimes per year for a typical home plant.

## Installation

1. HACS → Integrations → ⋮ → Custom repositories → add this repository (category *Integration*).
2. Install **Swiss Feed-in Compensation** and restart Home Assistant.
3. Settings → Devices & services → Add integration → *Swiss Feed-in Compensation*.

Requires Home Assistant 2026.7 or newer with the recorder enabled.

## Configuration

| Step | Parameter | Description |
|---|---|---|
| Plant | Name, energy sensor | Sensor of the energy fed into the grid (kWh, `total_increasing`, with long-term statistics). |
| Plant data | Technology, capacity, self-consumption, commissioning date, smart meter since | Determine the minimum compensation and the applicable rule. PV capacity = DC peak power of the modules in kWp (Art. 13 EnV), not the inverter power. |
| Billing | Mode, surcharge, VAT rate | *Legal (automatic)*, *Fixed price* or *Price from sensor*. VAT only if you are VAT-registered. |
| Legal | Calculation rule, provisional price, difference amount, negative spot prices, minimum override, ENTSO-E token | Defaults follow the law. |
| Settings | Demo mode, start date, current compensation statistic | Demo mode (default on): calculate only, write no statistic. Start date: the integration calculates from this day; before it, its statistic copies the current compensation statistic of the Energy dashboard (pre-filled). |

**Options** (menu): *Plant or billing changed (from a date)* adds a dated configuration change (e.g. smart meter installed, plant extended); a change valid from a past day creates a repair issue that shows the effect and recalculates on confirmation. *Demo mode, start date, previous statistic* changes the settings above. **Reconfigure** changes the energy sensor or the ENTSO-E token.

Details for every field: [user guide](docs/user-guide.md#4-setup-wizard-field-by-field).

### Energy dashboard

The integration never switches the dashboard itself. When you are ready (demo mode off, recommended on or after the start date):

Settings → Dashboards → Energy → *Electricity grid* → pencil of your grid connection → *Export compensation* → *Use an entity tracking the total compensation* → select the statistic **«<Name> compensation»** (`ch_feedin_compensation:compensation_…`) → Save.

Use the statistic, not the `Compensation total` sensor: only the statistic is corrected retroactively. Step-by-step with screenshots, and what happens before/after the start date: [user guide, chapter 6](docs/user-guide.md#6-energy-dashboard-switching-to-the-integration).

## Entities

| Entity | Description |
|---|---|
| Feed-in price | Price of the current hour in CHF/kWh; attributes: status (final / provisional / estimated / pending), rule, legal basis, RMP, minimum, spot, FX. |
| Compensation total | Cumulative compensation (value of the statistic; in demo mode the calculated value). Attributes: demo mode, start date. |
| Reference market price | Latest published RMP for the plant's technology. |
| Minimum compensation (diagnostic) | Applicable minimum in CHF/kWh. |
| Last statistic update (diagnostic) | Time of the last write. |
| Spot price (disabled by default) | Current day-ahead price in CHF/kWh. |

## Actions

| Action | Description |
|---|---|
| `ch_feedin_compensation.backfill` | Recalculate a period (`start`, optional `end`, `dry_run`). Returns old/new totals, difference and per-quarter breakdown. |
| `ch_feedin_compensation.refresh_reference_prices` | Download the RMP now and recalculate changed quarters. |
| `ch_feedin_compensation.set_reference_price` | Enter an RMP manually (CHF/MWh) for a quarter not yet published; omit the price to remove it. |

Example – preview a recalculation of Q2/2026:

```yaml
action: ch_feedin_compensation.backfill
data:
  config_entry_id: 01J...
  start: "2026-04-01"
  end: "2026-07-01"
  dry_run: true
```

## How data is updated

Every hour at minute 12 (after the recorder has compiled the hourly statistics) the integration appends new hours. Once a day it recalculates all quarters that are not final yet and checks the statistic for inconsistencies (self-healing). The RMP file is checked daily, and hourly during the publication window after quarter end. Corrections rewrite all rows from the first changed hour in one recorder transaction.

## Known limitations

* The SNB RSS feed covers the last 7 working days only; older gaps are filled with the ECB reference rate (see [Exchange rates](#exchange-rates-from-2027)).
* 15-minute spot pricing uses 5-minute statistics, which the recorder keeps for 10 days by default; older periods are priced hourly.
* The law is not conclusive for plants without smart meter after 2027; the spot rule is used and a repair issue is raised.
* Plants ≥ 150 kW have no legal minimum; agree the price with your grid operator.

## Troubleshooting

* **Repair issue «no energy statistics»**: the energy sensor needs `state_class: total_increasing` and unit kWh.
* **Values look provisional**: check the *status* attribute of the price sensor; RMP is published about two weeks after quarter end.
* **Download diagnostics** (device page → ⋮ → Download diagnostics); the ENTSO-E token is redacted.

## Removal

Settings → Devices & services → Swiss Feed-in Compensation → ⋮ → Delete. The price cache is removed. The integration's statistic is kept if the Energy dashboard still uses it (history stays visible, no new hours), otherwise it is deleted. Other statistics are never touched. See [user guide, chapter 11](docs/user-guide.md#11-switching-back-and-removing-the-integration).

## License

MIT

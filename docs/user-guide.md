# User guide – Swiss Feed-in Compensation

This guide explains every step, field and setting of the integration from a user's point of view: **what it does, when you need it and what you should enter.** Screenshots are from Home Assistant 2026.10 (English UI); the integration is also available in German, French and Italian.

**Contents**

1. [What the integration does](#1-what-the-integration-does)
2. [Safety first: what is never changed](#2-safety-first-what-is-never-changed)
3. [Recommended procedure](#3-recommended-procedure)
4. [Setup wizard, field by field](#4-setup-wizard-field-by-field)
5. [Changing the configuration later](#5-changing-the-configuration-later)
6. [Energy dashboard: switching to the integration](#6-energy-dashboard-switching-to-the-integration)
7. [What happens to your statistics](#7-what-happens-to-your-statistics)
8. [Sensors](#8-sensors)
9. [Actions](#9-actions)
10. [Repair messages](#10-repair-messages)
11. [Switching back and removing the integration](#11-switching-back-and-removing-the-integration)
12. [FAQ](#12-faq)

---

## 1. What the integration does

Since 2026 the compensation for energy fed into the grid in Switzerland depends on prices that are only known **after** the energy has been fed in:

* **2026:** the quarterly reference market price (RMP) of the Swiss Federal Office of Energy (BFE), but at least the legal minimum. The RMP of a quarter is published about two weeks after the quarter ends.
* **From 2027:** the hourly (15-minute) spot price, plus a quarterly difference amount that again depends on the RMP.

Home Assistant's Energy dashboard can only multiply the energy by a price that is known at the time. The integration therefore keeps its **own compensation statistic** in CHF:

1. Every hour it adds the new hours with the best price known at that moment (for example the legal minimum while the RMP is not yet published). These values are *provisional*.
2. As soon as the BFE publishes the RMP, it **recalculates the whole quarter and rewrites the statistic retroactively**. The Energy dashboard then shows the correct amounts for the past days, weeks and months.

You see the result in the Energy dashboard once you select the integration's statistic there (chapter 6). Until then the integration works in the background and changes nothing that you see in the dashboard.

## 2. Safety first: what is never changed

| | Demo mode **on** | Demo mode **off** |
|---|---|---|
| Energy dashboard configuration | never changed | never changed – only you switch it (chapter 6) |
| Statistics of your sensors (energy, Home Assistant's own compensation, …) | never changed | never changed |
| The integration's own statistic «*Name* compensation» | **not created, not written** | created and kept up to date |
| Days **before the start date** in the integration's statistic | – | exact copy of the compensation your dashboard shows today |
| Sensors of the integration (price, total, …) | shown | shown |

In short:

* **Demo mode** = the integration runs and calculates, but writes no statistic at all. Your Energy dashboard is guaranteed to stay as it is. Use it to test.
* **Start date** = from this day on the integration calculates the compensation itself and may correct it retroactively. **Everything before this day stays exactly as your dashboard shows it today**, also after switching the dashboard.

Example: start date **1 April 2026**

| Period | In the integration's statistic |
|---|---|
| until 31 March 2026 (and all earlier years) | copied 1:1 from the compensation your Energy dashboard shows today; never recalculated |
| from 1 April 2026 until today | calculated by the integration; corrected retroactively whenever the BFE publishes or corrects a reference price |

## 3. Recommended procedure

1. **Install and set up with demo mode on** (default). Nothing is written.
2. **Compare** for a few days: the sensor *Compensation total* shows what the integration would book (for all days from the start date, plus the copied values before it). Compare it with your utility's credit notes. The *Feed-in price* sensor shows the price per kWh and, in its attributes, which rule and which reference price were used.
3. **Choose the start date:** the day from which your grid operator pays according to the new rules (ask them, or look at your credit note). It may lie in the past or in the future.
4. **Turn demo mode off** (Options → *Demo mode, start date, previous statistic*). The integration now creates its statistic. **Your dashboard still shows the old values**, because it still uses Home Assistant's own compensation.
5. **On or after the start date, switch the Energy dashboard** to the integration's statistic (chapter 6). Before the start date nothing changes visibly; from the start date on you see the correct, later corrected compensation.

> **Why on or after the start date?** As soon as you switch, Home Assistant stops recording its own compensation for this sensor. If you switch *before* the start date, there is nothing left to copy for the days between the switch and the start date; the integration then calculates these days itself (legal rules) instead of leaving them empty. If your utility still pays the old price in that period, switch on the start date.

## 4. Setup wizard, field by field

Settings → Devices & services → **Add integration** → *Swiss Feed-in Compensation*. You can add several plants (one per energy sensor).

### 4.1 Plant

![Plant step](images/01-user.png)

| Field | What to enter | Effect |
|---|---|---|
| **Name** | Any name, e.g. «Solar» or «PV roof». | Name of the device and prefix of all sensors (`sensor.solar_…`). The statistic is called «*Name* compensation». |
| **Energy fed into the grid** | The sensor that counts the energy **you feed into the grid** in kWh, always increasing – usually the return meter of your smart meter or inverter (the same sensor you use under *Energy exported to grid* in the Energy dashboard). | All amounts are calculated from the hourly statistics of this sensor. It must have long-term statistics (state class `total_increasing`, unit kWh/Wh). Not the PV production! Self-consumed energy is not compensated. |

### 4.2 Plant data

![Plant data step](images/02-plant.png)

| Field | What to enter | Effect |
|---|---|---|
| **Technology** | The type of your plant. | ![Technology selection](images/02a-technology.png) Selects the reference market price (each technology has its own) and the minimum compensation. |
| **Installed capacity** (kW / kWp) | As defined in Art. 13 EnV: **photovoltaics: DC peak power of the modules in kWp** (sum of the module ratings on the data sheet, front side) – *not* the inverter power. Example: 30 modules × 400 Wp = 12 kWp, even with a 10 kW inverter. Hydropower: mean mechanical gross power. Wind and biomass: generator rating. | Decides the minimum: PV below 30 kW: 6 Rp./kWh; PV 30–150 kW with self-consumption: 180/capacity Rp./kWh; hydro below 150 kW: 12 Rp./kWh; from 150 kW no minimum. |
| **With self-consumption** | On if you use part of your production yourself (normal case for houses). | Only matters for PV plants from 30 kW: without self-consumption the minimum is 6.2 Rp./kWh. |
| **Commissioning date** | Day the plant first fed into the grid. | Plants commissioned before 2027 may keep the 2026 method during 2027 as long as they have no smart meter (transition rule, Art. 80c EnV). |
| **Smart meter installed on** | Leave **empty** if you have no smart meter. Otherwise the installation day. | Ends the 2027 transition rule on that day; from then the spot price rule applies. If a smart meter is installed later, enter it via Options → *Plant or billing changed*. |

### 4.3 Billing

![Billing step](images/03-billing.png)

| Field | What to enter | Effect |
|---|---|---|
| **Billing** | ![Billing modes](images/03a-billing-modes.png) **Legal (automatic)** in almost all cases. **Fixed price** only if your utility pays a fixed price per kWh by contract. **Price from sensor** if you already have a sensor with the correct price in CHF/kWh. | Legal: the integration determines the price per day according to the law. Fixed/sensor: the price is taken as given; no reference prices and no retroactive corrections are needed. |
| **Surcharge** (Rp./kWh) | An additional amount your utility pays on top of the legal compensation, e.g. for guarantees of origin (HKN). `0` if none. Excl. VAT. | Added to every kWh. Only used with *Legal* billing (with a fixed price, enter the total price). |
| **VAT rate** (%) | Only if you are registered for VAT and your utility pays VAT on top (e.g. 8.1). Otherwise empty. | All prices are multiplied by (1 + rate). |

**Fixed price** – next step:

![Fixed price](images/03b-fixed.png)

| Field | What to enter | Effect |
|---|---|---|
| **Price** (CHF/kWh) | The agreed price per kWh excl. VAT, e.g. `0.11`. | Every kWh from the start date is valued with this price. |

**Price from sensor** – next step:

![Price sensor](images/03c-price-entity.png)

| Field | What to enter | Effect |
|---|---|---|
| **Price sensor** | A sensor whose state is the price in CHF/kWh (e.g. a dynamic tariff). | The hourly mean of this sensor is used as price for that hour. Hours without a value are booked as 0 and filled in once the value is there. |

### 4.4 Legal compensation (only with *Legal* billing)

![Legal step](images/04-legal.png)

All defaults follow the law. Change them only if your utility tells you it calculates differently.

| Field | Default | When to change | Effect |
|---|---|---|---|
| **Calculation rule** | Automatic (by law) | Only if your utility explicitly uses one method all the time. | *Automatic* chooses the legal rule for each day (2026 quarterly price, 2027 transition or spot price). *Always quarterly reference price* / *Always spot price* force one method. |
| **Price until the reference price is published** | Minimum compensation | If your utility pays a different advance. | Price used for the current quarter until the BFE publishes the RMP. *Minimum*: the legal minimum (the real value is never lower). *Last published reference price*: the RMP of the previous quarter. *Fixed value*: your own value (next field). The quarter is corrected automatically after publication. |
| **Fixed provisional price** | empty | Only with *Fixed value* above. | The advance price in CHF/kWh. |
| **Difference amount until publication (from 2027)** | Estimate from spot prices | Rarely. | From 2027 you receive the spot price plus a difference amount if the RMP is below the minimum. Until the RMP is known, *Estimate* calculates it from the spot prices of the quarter so far, *Zero* books nothing. Corrected after publication. |
| **Negative spot prices** | Pass through (by law) | Only if your contract says hours with negative prices are paid at 0. | From 2027: hours with negative market prices reduce the compensation (legal). *Floor at 0* never books negative amounts. |
| **Override minimum compensation** (Rp./kWh) | empty | Only if your utility applies a different minimum, e.g. for plants ≥ 150 kW. | Replaces the legal minimum. |
| **ENTSO-E API token** | empty | Optional, from 2027. | Primary source of the Swiss spot price. Without token the free Energy-Charts data is used. Get a token at transparency.entsoe.eu (free registration). |

### 4.5 Demo mode, start date and previous statistic

![Settings step](images/05-settings.png)

| Field | Default | What to enter | Effect |
|---|---|---|---|
| **Demo mode** | **on** | Leave on while you test. Turn it off when you want to use the result in the Energy dashboard. | On: calculation and sensors only, **no statistic is written**. Off: the integration keeps its statistic «*Name* compensation» up to date. In neither case is the Energy dashboard changed. |
| **Start date** | 1 January 2026 | The day from which your utility pays according to the new rules. Past or future. | From this day on the integration calculates (and corrects). Before this day its statistic is a copy of the previous statistic (next field). |
| **Current compensation statistic of the Energy dashboard** | pre-filled if found | The compensation your Energy dashboard shows today for this sensor – usually «*Sensor* Compensation» (created by Home Assistant when you entered a price in the Energy configuration). Leave **empty** if your dashboard has no compensation yet. | Its values are copied for all hours before the start date, so the dashboard looks exactly the same before the start date after switching. Empty: hours before the start date are 0. |

After *Submit* the device is created:

![Done](images/06-done.png)

## 5. Changing the configuration later

Settings → Devices & services → Swiss Feed-in Compensation → **⚙ Configure** opens a menu:

![Options menu](images/11-options-menu.png)

### 5.1 Plant or billing changed (from a date)

Use this when something **really changed at a certain day**: smart meter installed, plant extended, new contract, VAT registration. The previous values remain valid before that day, so past amounts are not falsified.

![Change plant or billing](images/12-options-change.png)

| Field | What to enter | Effect |
|---|---|---|
| **Valid from** | The day of the change. Default: today. | The new values apply from this day. If you enter the same day again, that entry is replaced (use this to correct a typo). |
| Plant data, billing and legal fields | As in chapter 4. | Same as in the setup. |

**If *Valid from* lies in the past**, nothing is rewritten immediately. A repair message appears (Settings → Repairs) that shows the old and the new total and the difference in CHF. The statistic is only recalculated when you confirm it there. In demo mode the preview is shown as well, but nothing is written.

### 5.2 Demo mode, start date, previous statistic

The same fields as in [4.5](#45-demo-mode-start-date-and-previous-statistic):

![Settings in the options](images/13-options-settings.png)

* **Turning demo mode off** creates the statistic at the next update (within a minute after saving).
* **Turning demo mode on again** stops all writing. An already created statistic stays as it is (it is not deleted).
* **Changing the start date** rewrites the integration's statistic at the next update: hours before the new date are copied from the previous statistic, hours from the new date are calculated. Nothing else is touched.
* **Changing or clearing the previous statistic** re-copies all hours before the start date (or sets them to 0 if cleared).

### 5.3 Reconfigure

Settings → Devices & services → Swiss Feed-in Compensation → ⋮ → **Reconfigure** changes the energy sensor or the ENTSO-E token. Changing the energy sensor recalculates the statistic from the start date.

## 6. Energy dashboard: switching to the integration

**Prerequisites:** demo mode is off and the statistic exists (the sensor *Last statistic update* shows a time). Recommended: do this on or after the start date (see [chapter 3](#3-recommended-procedure)).

1. Settings → Dashboards → **Energy** (or Energy dashboard → ⋮ → Energy configuration).
2. Under *Electricity grid* click the **pencil** of your grid connection.
3. Scroll to **Export compensation**. Today it is usually *Use a static rate* or *Use an entity with current rate*:

   ![Before](images/21-energy-before.png)

4. Select **Use an entity tracking the total compensation**.
5. In *Entity with the total compensation* type `compensation` and choose **«*Name* compensation» – Swiss Feed-in Compensation** (the entry with the chart icon). Do **not** choose «*Sensor* Compensation» (Home Assistant's old statistic) or the sensor *Compensation total*.

   ![Select the statistic](images/22-energy-pick.png)

6. It should look like this. Click **Save**.

   ![After](images/23-energy-after.png)

The dashboard now shows the integration's values, for example in *Totals*:

![Energy dashboard totals](images/24-energy-totals.png)

What you see after switching:

* **Before the start date:** the same amounts as before (copied).
* **From the start date:** the integration's amounts. Days of the current quarter are provisional (usually the minimum) and are corrected after the RMP publication; you may see the amounts of past weeks change then. That is intended.
* **Today:** the newest hour appears about 15 minutes after the full hour (the integration writes at minute 12, after Home Assistant has compiled the hourly statistics).

Why the statistic and not the sensor *Compensation total*: only the statistic can be corrected for the past. The sensor only shows the current total.

## 7. What happens to your statistics

### 7.1 Two kinds of statistics in Home Assistant

| | Short-term statistics | Long-term statistics |
|---|---|---|
| Resolution | 5 minutes | 1 hour (days, months and years are summed up from it) |
| Kept | 10 days (recorder setting `purge_keep_days`) | **forever** (not purged) |
| Used by the Energy dashboard | partly for today | for all periods |

The integration's statistic is a **long-term statistic** with one value per hour. It is kept forever, like your energy statistics. The recorder purge (10 days) does not affect it.

### 7.2 Timeline of a quarter (legal billing)

Example for Q2 2026 (April–June):

| When | What happens in the statistic |
|---|---|
| April–June, every hour | New hours are added with the provisional price (default: legal minimum). |
| Early July – mid July | The BFE publishes the RMP of Q2 (by the 10th working day after the quarter). The integration checks the file daily, and every hour during this period. |
| Right after publication | **All hours of April, May and June are recalculated and rewritten** in one step. If the RMP is above the minimum, the past amounts increase. |
| Any time later | If the BFE corrects a published price, the affected quarter is recalculated again. |

So amounts can change **up to about 3½ months back** in normal operation (the first day of a quarter until the publication after its end), and any time later if the BFE corrects a price or you confirm a recalculation.

### 7.3 Retroactive changes in detail

| Trigger | Range rewritten | Confirmation needed |
|---|---|---|
| RMP published or corrected | the affected quarter(s) | no (automatic) |
| Daily check | all quarters that are not final yet; repair if the statistic was damaged | no |
| Options change with *Valid from* in the past | from *Valid from* | **yes** (repair message) |
| Start date or previous statistic changed | from the earlier of the old and new start date (or everything before the start date) | no (you changed the setting) |
| Action *Recalculate* | the period you choose | you start it yourself (dry run possible) |

When the integration rewrites, the amounts of **all later hours** are kept; only the running total is adjusted. Hours before the rewritten period are never touched.

### 7.4 From 2027: spot prices and 15-minute values

The spot price changes every 15 minutes. To calculate exactly, the integration uses the 5-minute short-term statistics of your energy sensor, which exist for 10 days. Normally every hour is calculated shortly after it ends, so this is not a limit. If Home Assistant was offline for more than about 9 days, the missing hours are calculated with hourly values (slightly less exact). Exchange rates: see the README, section *Exchange rates*.

### 7.5 Home Assistant's own compensation statistic

When you enter a static rate or a rate entity in the Energy configuration, Home Assistant creates a sensor «*Sensor* Compensation» and its statistic. After you switch to the integration, Home Assistant no longer updates it. Its history stays in the database.

* Developer tools → Statistics may list it with an issue and offer to delete it. **Keep it** as long as you use the integration: it is the source for the days before the start date. (The integration keeps the copied values even if it is deleted, but cannot copy them again, for example after an earlier start date.)
* Home Assistant's statistics of your energy sensors are not changed in any way.

## 8. Sensors

Device page (Settings → Devices & services → Swiss Feed-in Compensation → device):

![Device page](images/10-device.png)

| Sensor | Shows | Useful for |
|---|---|---|
| **Compensation total** (CHF) | Total of the integration's statistic. In demo mode: what the total *would* be. Attributes: `demo_mode`, `start_date`. | Comparing with your credit notes. Not for the Energy dashboard (no history correction). |
| **Feed-in price** (CHF/kWh) | Price of the current hour incl. surcharge and VAT. Attributes: `status` (*final*, *provisional*, *estimated*, *pending*), `rule`, `legal_basis`, `quarter`, `reference_price_chf_kwh`, `minimum_chf_kwh`, `spot_chf_kwh`, `difference_chf_kwh`, `fx_chf_per_eur`, `fx_source`, `notices`. | Automations, e.g. charging the car when feeding in pays little. |
| **Reference market price** (CHF/kWh) | Latest published RMP of your technology, attribute `quarter`. | Checking the BFE publication. |
| **Minimum compensation** (diagnostic) | Legal minimum for your plant. | Checking your plant data. |
| **Last statistic update** (diagnostic) | Time of the last write. *Unknown* in demo mode. | Checking that the statistic is updated. |
| **Spot price** (disabled by default) | Current day-ahead price in CHF/kWh (from 2027). | Enable it on the device page if needed. |

## 9. Actions

Developer tools → Actions (also usable in automations and scripts).

### Recalculate (`ch_feedin_compensation.backfill`)

![Recalculate action](images/30-action-backfill.png)

| Field | What to enter | Effect |
|---|---|---|
| **Plant** | The integration entry. | – |
| **Start** | First day to recalculate. | Days before the start date are not calculated (they are copied). |
| **End** | Optional; the day *after* the last day. Empty = until now. | – |
| **Dry run** | On to only see the result. | On: nothing is written; the response shows old and new total, difference and each quarter. In demo mode it is always a dry run. |

Normally you never need this action – corrections happen automatically. Use it with dry run to check the effect of a change, or after a known problem with your energy sensor.

### Refresh reference prices (`ch_feedin_compensation.refresh_reference_prices`)

Downloads the BFE reference prices immediately (instead of waiting for the next check) and recalculates changed quarters.

### Set reference price (`ch_feedin_compensation.set_reference_price`)

| Field | What to enter |
|---|---|
| **Quarter** | e.g. `2026-Q4` |
| **Price** | RMP in CHF/MWh excl. VAT, as published or communicated by your utility. Leave empty to remove a manual value. |

Only used while the BFE has not published that quarter; the official value always wins.

## 10. Repair messages

Settings → Repairs may show:

| Message | Meaning | What to do |
|---|---|---|
| *Recalculation from …* | You changed the configuration with a past *Valid from*. Shows old/new total and difference. | Submit to rewrite, or ignore to keep the old values. |
| *No energy statistics* | The energy sensor has no long-term statistics. | Check state class `total_increasing` and unit kWh, or choose another sensor (Reconfigure). |
| *No smart meter* | 2027 transition ended and no smart-meter date is entered. | Ask your grid operator and enter the date via Options. |
| *New plant without smart meter* | Plants commissioned from 2027 need a smart meter. | Enter the smart-meter date. |
| *No minimum compensation* | Plant ≥ 150 kW has no legal minimum. | Agree the price with your utility; configure a fixed price or price sensor if needed. |

## 11. Switching back and removing the integration

### 11.1 Your utility changes to a fixed price or another tariff (recommended way)

Do **not** switch the Energy dashboard back. Keep the integration and change its billing from the day of the change:

1. Settings → Devices & services → Swiss Feed-in Compensation → ⚙ **Configure** → **Plant or billing changed (from a date)**.
2. **Valid from:** the first day of the new tariff.
3. Keep the plant data, then under **Billing** choose
   * **Fixed price** – if you get a fixed price per kWh, or
   * **Price from sensor** – if the price comes from a sensor (e.g. a dynamic tariff).
4. Enter the price (or select the sensor) and submit.

Result:

* The integration's statistic continues **without any gap**; the Energy dashboard stays as it is.
* Days before *Valid from* keep their amounts (including later corrections of quarters before that day).
* From *Valid from* on, every kWh is valued with the new price; no reference prices are needed any more.
* If *Valid from* lies in the past, a repair message shows the effect first (chapter 5.1).

This is also the way back to «the same as before»: a fixed price in the integration gives the same amounts as *Use a static rate* in the Energy configuration.

### 11.2 Switching the dashboard back to Home Assistant's own compensation

**Switch back** to the old method: Energy configuration → your grid connection → *Export compensation* → select your previous method (static rate or rate entity) again → Save. Home Assistant continues its old statistic from now on; **the period in which the integration was used is empty (0) in the dashboard**, because Home Assistant did not record its own compensation during that time.

### 11.3 Removing the integration

**Remove** the integration: Settings → Devices & services → Swiss Feed-in Compensation → ⋮ → Delete.

* If the Energy dashboard **still uses** the integration's statistic, the statistic is **kept**. The dashboard keeps showing all past amounts; from the removal on, no new hours are added. You can then switch the dashboard back for the future (see above) – but that again shows the whole history from Home Assistant's own statistic, with the gap described above.
* If the dashboard does **not** use it, the statistic is deleted together with the cache.

Your energy statistics and Home Assistant's own compensation statistic are never affected. A kept statistic can be removed later in Developer tools → Statistics, if Home Assistant offers it there; otherwise it simply stays (it needs very little space).

If you only want to pause the integration, disable it instead of deleting it: the statistic is kept, and missing hours are added after enabling it again.

## 12. FAQ

**My dashboard did not change after installing.** Correct – the dashboard only changes after you switch it (chapter 6), and before the start date it stays the same even then.

**The integration's total differs from my credit note.** Check the *status* attribute of the price sensor: before the RMP publication, hours are provisional. Also check surcharge, VAT and capacity. Utilities sometimes round or bill per meter reading period, which can cause small differences.

**Can the start date lie in the future?** Yes. Until that day the statistic is a copy of your current compensation. Switch the dashboard on or after that day (chapter 3).

**Demo mode is on but I see a statistic.** It was created while demo mode was off. Demo mode stops writing; it does not delete anything.

**Does the integration need internet?** Yes: BFE (reference prices), and from 2027 ENTSO-E or Energy-Charts (spot prices) and SNB/ECB (exchange rates). Prices are cached; short outages are caught up automatically.

**Where do I report problems?** [GitHub issues](https://github.com/vistalba/homeassistant-ch-feedin-compensation/issues). Please attach the diagnostics file (device page → *Download diagnostics*; the ENTSO-E token is removed automatically).

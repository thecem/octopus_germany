# Octopus Germany Integration for Home Assistant

Language / Sprache: [English](README.md) | [Deutsch](README.de.md)

[![Open Marketplace repository on My Home Assistant](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=thecem&repository=octopus_germany&category=integration)

[![Latest release](https://img.shields.io/github/v/release/thecem/octopus_germany?label=release&color=41BDF5&logo=github&logoColor=white)](https://github.com/thecem/octopus_germany/releases/latest)
[![Minimum Home Assistant version](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2Fthecem%2Foctopus_germany%2Fmain%2Fhacs.json&query=%24.homeassistant&label=Home%20Assistant%20%E2%89%A5&color=41BDF5&logo=homeassistant&logoColor=white)](../../hacs.json)
[![License](https://img.shields.io/github/license/thecem/octopus_germany?color=41BDF5)](../../LICENSE)

[![GitHub stars](https://img.shields.io/github/stars/thecem/octopus_germany?label=stars&color=41BDF5&logo=github&logoColor=white)](https://github.com/thecem/octopus_germany/stargazers)
[![GitHub release downloads](https://img.shields.io/github/downloads/thecem/octopus_germany/total?label=downloads%20since%2011%2F2026&color=41BDF5&logo=github&logoColor=white)](https://github.com/thecem/octopus_germany/releases)
[![Active Home Assistant installations](https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fanalytics.home-assistant.io%2Fcustom_integrations.json&query=%24.octopus_germany.total&label=active%20installations&color=41BDF5&logo=homeassistant&logoColor=white&cacheSeconds=21600)](https://analytics.home-assistant.io/custom_integrations)

This custom component integrates Octopus Germany services with Home Assistant, providing access to your energy account data, electricity prices, device control, and vehicle charging preferences.

*This integration is in no way affiliated with Octopus Energy.*

Requires Home Assistant **2026.11.0 or newer**. Development and regression
tests target Home Assistant **2026.12.0**, as installed by the development
container setup. The minimum supported version is declared in `../../hacs.json`.
Local brand icons are the existing integration assets from
[Home Assistant Brands](https://github.com/home-assistant/brands/tree/2f58791c0fcd701b195506a076f18e0248dc2ef9/custom_integrations/octopus_germany).
Validation and release workflows use Ubuntu 24.04 and Node-24-based checkout.

**About the counters:** Downloads count GitHub release-asset downloads across
all releases, including repeated downloads and updates. Counting began with
ZIP release assets in November 2026; earlier installations are not included.
Active installations come from voluntary Home Assistant Analytics reporting
and do not represent every user. The two counters measure different things.

---

**💚 Support the Project**
[![GitHub Sponsors](https://img.shields.io/badge/GitHub%20Sponsors-Sponsor-ea4aaa?logo=githubsponsors&logoColor=white)](https://github.com/sponsors/thecem)
[![Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/K3K71LPRM2)

GitHub Sponsors is now available. You can support the project through
GitHub Sponsors or Ko-fi.

**⚡ New to Octopus Energy Germany?**
[![Octopus Energy Referral](https://img.shields.io/badge/🐙_Get_150€_as_a_new_customer-Join_Octopus_Energy-00D9FF?style=for-the-badge&logoColor=white)](https://octopusenergy.de/empfehlungen?referralCode=free-cat-744)

Sign up through my referral link and receive **150 €** as a bill credit. Eligibility conditions apply.

## Features

- **Account Information**: Electricity and gas balance tracking across multiple accounts
- **Energy Pricing**: Real-time electricity tariff prices with support for:
  - Simple tariffs (fixed rate)
  - Time of Use tariffs (GO, STANDARD rates)
  - Dynamic tariffs (with real-time pricing using unit rate forecasts)
  - Heat tariffs (for heat pumps)
- **Multi-Ledger Support**: Electricity, Gas, Heat, and other ledger types
- **Device Control**: Smart charging control for electric vehicles and charge points
- **Boost Charging**: Instant charge boost functionality (requires smart charging enabled)
- **Intelligent Dispatching**: Real-time status of Octopus Intelligent charge scheduling
- **Octopus Historical Data Readout**: Read historical consumption and meter readings stored by Octopus
- **Energy Dashboard Statistics**: Reconcile late or corrected Octopus consumption readings over the last 30 completed local days; incomplete or conflicting intervals do not overwrite existing hours.
- **Multi-Account**: Support for multiple Octopus accounts under one integration
- **Gas infrastructure monitoring** (MALO/MELO numbers, meters, readings)
- **Latest Electricity meter reading**
- **Gas contract tracking** with expiry countdown
- **[octopus-energy-rates-card](https://github.com/lozzd/octopus-energy-rates-card) compatibility** for dynamic tariff visualization

## API Support

The integration uses two GraphQL endpoints:

| API | Endpoint | Purpose |
|---|---|---|
| OEG Kraken GraphQL | `https://api.oeg-kraken.energy/v1/graphql/` | Authentication, accounts, agreements, prices, smart-meter/meter data, and Intelligent/SmartFlex device control |
| OE Backend GraphQL | `https://api.backend.octopusenergy.de/v1/graphql/` | Variable grid fees (`variableGridFees`), authenticated with the same Kraken token |

- [Kraken GraphQL documentation](https://developer.oeg-kraken.energy/graphql/)
- [Octopus developer documentation including the REST reference](https://developer.oeg-kraken.energy/): background information; this integration does not currently call Octopus REST endpoints.
- Schema snapshots: [OEG Kraken](oeg_graphql_schema.yaml) and [OE Backend](oe_backend_graphql_schema.json).

`https://my.octopusenergy.de/` is the customer-portal link shown on devices,
not an additional API endpoint.

## Installation

### Home Assistant Marketplace

1. Open **Settings** > **Marketplace**
2. Search for **Octopus Germany**. If not listed, select **Add from link** and enter `https://github.com/thecem/octopus_germany` (connect GitHub when prompted)
3. Install the integration
4. Restart Home Assistant
5. Add the integration under **Settings** > **Devices & Services** > **Add Integration**

### Coming from HACS

Home Assistant 2026.11 automatically migrates HACS content at startup.
Installed integrations, custom repositories, and update entity IDs remain;
HACS itself is removed. Do not uninstall Octopus Germany or recreate its
entities. Existing HACS repository buttons still open in Marketplace.
Keep `hacs.json`: Marketplace needs it to update custom repositories.

If your own templates use `integration_entities('hacs')`, change them to
`integration_entities('marketplace')`. Restart requirements now appear in
**Settings** > **System** > **Repairs**, not update `release_summary`
attributes. YAML dashboard resources should use `/local/community/`
instead of `/hacsfiles/` (old paths still work).
See [Home Assistant's migration guide](https://www.home-assistant.io/integrations/marketplace/#coming-from-hacs).

Marketplace installs the `octopus_germany.zip` release asset. Its native
download count comes from GitHub for the selected release asset; it is not a
lifetime total or the active-installation count shown in the badge above.

If downloads appear on GitHub but not in Marketplace, select **Update
information** in the repository page's three-dot menu. The selected version
must be a release with `octopus_germany.zip` (v0.0.202 or newer), not the `main`
branch or an older release without an asset. Zero counts are hidden.
GitHub/catalog data and badges can have different cache lifetimes; check for
GitHub rate-limit notices or failed refreshes.

### Manual Installation

1. Copy the `octopus_germany` directory to your Home Assistant `custom_components` directory
2. Restart Home Assistant
3. Add the integration via the UI under **Settings** > **Devices & Services** > **Add Integration**

### Removing the integration

Remove the Octopus Germany integration under **Settings** > **Devices & Services**.
To uninstall its code as well, remove it from Marketplace (or delete the manually
installed `custom_components/octopus_germany` directory) and restart Home Assistant.
Exported files under `/config/octopus_germany/exports` are not removed by the
integration; delete them manually only if no longer needed. Check Home Assistant's
statistics tools before deciding whether to remove historical statistics.

## Configuration

The integration is configured via the Home Assistant UI:

1. Navigate to **Settings** > **Devices & Services**
2. Click **+ ADD INTEGRATION** and search for "Octopus Germany"
3. Enter your Octopus Energy Germany email and password
4. The integration will automatically fetch your account number and set up the entities

Each entry must use a distinct email address. When credentials change, the
original email remains reserved as the entry's existing unique ID; neither
entity IDs nor unique IDs are renamed by this check.

If all discovered accounts have an inactive status, credential validation
shows an error. Home Assistant retries setup when no active account is
available, or no account is found and no saved account number is available.
Responses without a status remain supported.

Integration entities now use names relative to their associated Home Assistant
device. Displayed names may change after updating; existing entity IDs, unique
IDs, and custom entity settings are retained. New entities may receive
different default entity IDs. Check the entity registry before using an ID in
automations or templates.

Vehicles and charge points deleted from the Octopus app can be removed manually
from their Home Assistant device page. Removal is allowed after a successful
Intelligent data refresh confirms the device is no longer returned by Octopus;
currently connected devices are protected.

### Polling and tariff availability

Base account and meter data are polled every 30 minutes by default. When Intelligent tariff support is detected, device and dispatch data use a separate three-minute coordinator. Both intervals can be configured in the integration options from 1 to 60 minutes. Electricity price sensors also update locally at Time-of-Use tariff boundaries, without waiting for the next base poll. Variable grid-fee entries with a `00:00:00` to `00:00:00` interval are treated as fallbacks behind specific intervals.

If a base-data poll fails for every account in an entry, coordinator-backed
entities become unavailable until a successful poll. Home Assistant retries
setup when the first poll fails.
It also retries after a failed login. During credential validation, network
errors are reported separately; other login failures do not assert that the
password is wrong. Validation uses a separate token from the running entry.

All-day grid-fee intervals supplied by the Octopus Energy (OE) API are logged at DEBUG level, not as recurring warnings. The diagnostic includes the grid operator, module, rate and validity period. An all-day rate alone is not evidence of a backend error; if time-varying fees are expected, the API schedule may be incomplete.

Smart-meter readings are requested only for accounts reporting smart-meter support, and Intelligent entities are created only when the corresponding capability or connected Intelligent devices are available.

Smart-meter CSV exports use paginated monthly ranges in the configured Home Assistant timezone. Source and reading-quality metadata are returned with the service response; internally consistent intervals can still be estimates, so check that metadata before treating a value as an actual meter reading.

Cost reports use agreement prices and the network operator's time-valid API rates. The report is an estimate, not a supplier invoice or a legal decision. It cannot reliably reconstruct dynamic-tariff bills without actual historical interval prices; forecasts are not historical prices. See [Electricity Cost Report](../../docs/COST_REPORT.md) for its formulas, inputs, CSV rows, and regulatory context.

When API rates are missing, an optional [operator-specific hourly schedule file](../../docs/examples/grid_fee_schedules.example.json) can supply separate values for each hour and validity period.

Each schedule year may also supply `module1_credit_net_eur`,
`module1_start_date` (eligibility), and `module3_start_date` (effective date)
when the action omits them. Explicit action values, including a zero credit,
take precedence. Missing credits and dates remain unset; no credit is assumed.

Generated CSV files are stored under `/config/octopus_germany/exports`. Each export creates a persistent Home Assistant notification with a file-scoped bearer-token download link. Validity defaults to 24 hours and is configurable in integration options (1 to 168 hours); changing the setting affects new exports only.

## Documentation Structure

To keep the repository start page compact, action details are documented in:

- [`docs/ACTIONS_AND_SERVICES.md`](../../docs/ACTIONS_AND_SERVICES.md)
- [Electricity cost-report reference](../../docs/COST_REPORT.md)

## Community Dashboard Example

[HWE70](https://github.com/HWE70) has shared a Lovelace dashboard example for
the Intelligent Go sensors in [Discussion #103](https://github.com/thecem/octopus_germany/discussions/103).
It combines tariff and balance information, dispatch windows, vehicle SoC and
target, charging preference, plugged status, meter identifiers, and charts for
dispatch history and charging sessions.

The dashboard requires the Home Assistant frontend card
[`custom:apexcharts-card`](https://github.com/RomRider/apexcharts-card). Before
using the example, install the card from **Settings** > **Marketplace** and
replace `a_xxxxxxxx` with your lower-case account number and
`your_vehicle` with the vehicle slug from your entity IDs.

## Entities

### Binary Sensors

#### Intelligent Dispatching
- **Entity ID pattern**: `binary_sensor.octopus_<account_number>_<device_id>_intelligent_dispatching`
- **Description**: Shows whether Octopus Intelligent is currently dispatching (active charging schedule)
- **State**: `on` when dispatching is active, `off` when inactive
- **Attributes**:
  - `account_number`: Your Octopus Energy account number
  - `electricity_balance`: Current account balance in EUR
  - `planned_dispatches`: List of upcoming charging sessions
  - `completed_dispatches`: List of completed charging sessions
  - `devices`: Information about connected smart devices
  - `provider`: Energy provider information
  - `vehicle_battery_size_in_kwh`: Vehicle battery capacity (if available)
  - `current_start`: Start time of current dispatch
  - `current_end`: End time of current dispatch
  - `products`: Energy product details
  - `malo_number`: Electricity meter point number
  - `melo_number`: Electricity meter number
  - `meter`: Meter information

#### Plugged-In
- **Entity ID pattern**: `binary_sensor.octopus_<account_number>_<device_id>_plugged`
- **Description**: Inferred plugged-in status of the SmartFlex device
- **State**:
  - `on`: Smart control active and `currentState != SMART_CONTROL_NOT_AVAILABLE`
  - `off`: Smart control active and `currentState == SMART_CONTROL_NOT_AVAILABLE`
  - `unknown`: Smart control suspended (`is_suspended = true`) or API cannot determine state
- **Attributes**:
  - `device_id`: Internal ID of the connected device
  - `device_name`: Name of the device
  - `device_type`: Type of the smart device
  - `current_state`: Raw SmartFlex current state from API
  - `current`: Raw SmartFlex current status from API
  - `is_suspended`: Whether smart charging is currently suspended
  - `plugged_in_inferred`: Derived boolean value used for the sensor state
  - `inference_note`: Explanation that state is inferred (API has no dedicated `isPlugged` field)

### Sensors

#### Electricity Price Sensor

- **Entity ID**: Existing IDs are preserved; check the entity registry for the
  ID assigned to a newly created sensor.
- **Description**: Shows the current electricity price in €/kWh
- **Statistics**: Measurement statistics in €/kWh. Home Assistant may prompt you to fix or clear old statistics after the update; existing historical statistics are not automatically deleted or corrected.
- **Tariff support**:
  - **Simple tariffs**: Displays the fixed rate
  - **Time of Use tariffs**: Automatically updates to show the currently active rate based on the time of day
  - **Dynamic tariffs**: Uses real-time pricing data from unit rate forecasts for the most accurate current price
  - **Heat tariffs**: Supports specific heat pump tariffs like Heat Light and shows the applicable rate
- **Attributes**:
  - `code`: Product code
  - `name`: Product name
  - `description`: Product description
  - `type`: Product type (Simple or TimeOfUse)
  - `valid_from`: Start date of validity
  - `valid_to`: End date of validity
  - `meter_id`: ID of your meter
  - `meter_number`: Number of your meter
  - `meter_type`: API-based meter classification: iMSys when `hasSmartMeterGateway` is true (mME + SMGW), otherwise the reported `meterType` (e.g. MME), or Unknown if absent
  - `account_number`: Your Octopus Energy account number
  - `malo_number`: Your electricity meter point number
  - `melo_number`: Your electricity meter number
  - `electricity_balance`: Your current account balance in EUR
  - `timeslots`: (For TimeOfUse tariffs) List of all time slots with their rates and activation times
  - `active_timeslot`: (For TimeOfUse tariffs) Currently active time slot name (e.g., "GO", "STANDARD")
  - `rates`: (For Dynamic tariffs) Rate data formatted for octopus-energy-rates-card compatibility
  - `rates_count`: (For Dynamic tariffs) Number of available rates
  - `unit_rate_forecast`: (For Dynamic tariffs) Native German API unit rate forecast data
  - `agreement_is_active`, `agreement_is_revoked`, `agreement_is_terminated`: Status of the currently selected agreement
  - `agreement_prices`: Gross, net and VAT details for every price tier in the current agreement
  - `agreements`: All electricity agreements returned by OE, including past, current and scheduled entries, with validity, status, unit-price tiers, net monthly standing charge and validity-dated gross standing charge rates

  `rates` and `unit_rate_forecast` remain available live for cards, templates and automations, but are excluded from Recorder to avoid oversized state attributes.

  Agreement standing-charge fields are retrieved separately from the comprehensive account query to keep that query within the OEG complexity budget.

Agreement price entries expose the original gross/net values in cents per kWh, normalized values in EUR per kWh, VAT percentage, price validity and Time-of-Use activation windows where available.

Electricity meter device labels and consumption sensor `meter_type` attributes use the same classification, with type metadata requested from both account and per-meter API queries. `shouldReceiveSmartMeterData` describes data availability expectations, not the physical meter type. Historical meters and their register readings remain available; missing type information does not imply a smart meter.

Each item in `agreements` contains `code`, `name`, `type`, `is_active`, `is_revoked`, `is_terminated`, `valid_from`, `valid_to`, `standing_charge_net_eur_per_month`, `standing_charge_gross_rates` and `prices`. Gross standing charge entries can contain `gross_eur_per_month`, `vat_percent`, `valid_from` and `valid_to`. Unit price entries can contain `name`, `gross_cents_per_kwh`, `gross_eur_per_kwh`, `net_cents_per_kwh`, `net_eur_per_kwh`, `vat_percent`, `price_valid_from`, `price_valid_to` and `activation_rules`.

#### Electricity Latest Reading Sensor

- **Entity ID**: `sensor.octopus_<account_number>_electricity_latest_reading`
- **Description**: Latest valid total import (`1.8.0`) reading from the selected meter, ordered by its timezone-aware `readAt` timestamp. The sensor is unavailable if no such reading exists; tariff and export registers are not used as fallbacks. Existing incorrect long-term statistics are not automatically corrected.
- **Unit**: kWh
- **Attributes**:
  - `reading_value`: Reading value in kWh
  - `reading_units`: Reading units (kWh)
  - `reading_date`: Date of the reading (formatted)
  - `reading_origin`: Origin of the reading (CUSTOMER, ESTIMATED, etc.)
  - `reading_type`: Type of reading (ACTUAL, ESTIMATED, etc.)

#### Electricity Meter Register Sensors

Meter discovery combines distinct meters from plural and singular API fields. A sensor is created for each OBIS register with at least one usable finite numeric reading. Empty, missing, or invalid registers do not create sensors; zero is a valid reading. Sensors use the meter ID and OBIS code for stable unique IDs. Their state is the latest register value, and `reading_history` contains all usable readings for that OBIS code with timestamp, value, origin and read type. Newly discovered meters and newly populated registers are added on coordinator updates without duplicates.

Register sensors are created whenever readings are available, even if the account has no MALO number:

- Import registers `1.8.x` (including `1.8.0`)
- Export registers `2.8.x` (including `2.8.0`)
- Other reported OBIS codes, displayed as neutral register sensors without an assumed unit or device/state class

Empty or missing OBIS codes and registers without usable numeric readings do not create register entities (zero is a valid reading). Newly populated registers are added on coordinator updates without duplicates. Existing entities are retained if readings later become unavailable.

Current and historical meters are discovered through OE's meter endpoint. Meter `activeFrom` and `activeTo` values identify the current meter. Sensors are grouped under a meter device named with the meter number (for example, `0251` or `1LGZ`). The device model uses `iMSys` when `hasSmartMeterGateway` is true; otherwise it uses an explicitly reported `meterType` (for example, `MME`). If the API omits type data, the device model is `Electricity Meter`; a false gateway flag alone does not prove MME. Register sensor attributes include the classified `meter_type`, raw `api_meter_type`, raw `has_smart_meter_gateway`, and `meter_type_source`, alongside meter ID/number, MALO number, active dates, latest reading time, and complete reading history for that register. Import/export sensors use kWh, energy device class and `total_increasing` state class. Existing `1.8.0`/`2.8.0` unique IDs remain unchanged.

#### Electricity Balance Sensor

- **Entity ID**: `sensor.octopus_<account_number>_electricity_balance`
- **Description**: Shows the current electricity account balance in EUR
- **Unit**: €
- **Note**: Only available for accounts with electricity service (MALO number present)

#### Section 14a Grid Fee Sensors

- **Module unique ID**: `octopus_<account_number>_14a_module`
  - Shows the module value exactly as reported by the OE backend, for example `MODULE_1`
  - This value alone does not prove that optional module 3 billing has been selected
- **Variable grid fee unique ID**: `octopus_<account_number>_variable_grid_fee`
  - Shows only the currently active grid fee component in EUR/kWh, not the complete electricity price
  - Attributes include rate type, current interval, next change, validity, grid operator, the complete `rates` array, and standardized `module_3_rates`
  - `module_3_rates` provides stable `NT`, `ST`, and `HT` keys, each with `periods`. Each period stores its net EUR/cent rates and validity once, with applicable start/end `intervals` nested below. The original API `rates` array is retained.
- **Combined electricity price unique ID**: `octopus_<account_number>_electricity_price_with_variable_grid_fee`
  - Gross Octopus tariff price plus the active net grid-fee difference from the STANDARD baseline, converted using the VAT rate reported with the active tariff
  - `price_combinations` groups today's equal tariff and Module 3 prices, with applicable intervals nested below each combination. It includes numeric price values and fixed-eight-decimal `*_display` strings. The state retains eight decimal places; the existing numeric attributes remain available for templates and automations
  - Assumes the Octopus tariff price already includes the STANDARD net grid fee; the OE-reported module is informational and does not prove which billing module is applied. The entity is unavailable if the price/VAT or a unique STANDARD baseline is missing.

A successful schedule response is cached for the local day. State changes at tariff boundaries are calculated locally without another API request. Sensors are only created when the OE backend returns grid fee data.

#### Gas Sensors

##### Gas Tariff Sensor
- **Entity ID**: `sensor.octopus_<account_number>_gas_tariff`
- **Description**: Shows the current gas product code and tariff details
- **Attributes**:
  - `code`: Product code
  - `name`: Product name
  - `description`: Product description
  - `type`: Product type
  - `valid_from`: Start date of validity
  - `valid_to`: End date of validity
  - `account_number`: Your Octopus Energy account number

##### Gas Balance Sensor
- **Entity ID**: `sensor.octopus_<account_number>_gas_balance`
- **Description**: Shows the current gas account balance in EUR
- **Unit**: €
- **Note**: Only available for accounts with gas service (gas MALO number present)

##### Gas Infrastructure Sensors
- **Entity ID**: `sensor.octopus_<account_number>_gas_malo_number`
- **Description**: Market location identifier for gas supply

- **Entity ID**: `sensor.octopus_<account_number>_gas_melo_number`
- **Description**: Meter location identifier for gas supply

- **Entity ID**: `sensor.octopus_<account_number>_gas_meter`
- **Description**: Current gas meter information with ID, number, and type
- **Attributes**:
  - `meter_id`: ID of your gas meter
  - `meter_number`: Number of your gas meter
  - `meter_type`: Type of your gas meter
  - `account_number`: Your Octopus Energy account number

##### Gas Reading and Price Sensors
- **Entity ID**: `sensor.octopus_<account_number>_gas_latest_reading`
- **Description**: Latest gas meter reading with timestamp and origin information
- **Unit**: m³
- **Attributes**:
  - `reading_value`: Reading value
  - `reading_units`: Reading units (m³)
  - `reading_date`: Date of the reading
  - `reading_origin`: Origin of the reading
  - `reading_type`: Type of reading
  - `register_obis_code`: OBIS code for the register
  - `meter_id`: ID of the meter
  - `account_number`: Your Octopus Energy account number

- **Entity ID**: `sensor.octopus_<account_number>_gas_price`
- **Description**: Current gas tariff rate from valid contracts
- **Unit**: €/kWh

- **Entity ID**: `sensor.octopus_<account_number>_gas_smart_reading`
- **Description**: Smart meter capability status (Enabled/Disabled)

##### Gas Contract Sensors
- **Entity ID**: `sensor.octopus_<account_number>_gas_contract_start`
- **Description**: Contract validity start date

- **Entity ID**: `sensor.octopus_<account_number>_gas_contract_end`
- **Description**: Contract validity end date

- **Entity ID**: `sensor.octopus_<account_number>_gas_contract_expiry_days`
- **Description**: Contract expiration countdown in days

#### Device Status Sensor

- **Entity ID**: `sensor.octopus_<account_number>_<device_id>_status`
- **Description**: Current status of your smart charging device (e.g., "PLUGGED_IN", "CHARGING", "FINISHED", etc.)
- **Attributes**:
  - `device_id`: Internal ID of the connected device
  - `device_name`: Name of the device
  - `device_model`: Vehicle model (if available)
  - `device_provider`: Device provider
  - `battery_size`: Battery capacity (if available)
  - `is_suspended`: Whether smart charging is currently suspended
  - `account_number`: Your Octopus Energy account number
  - `last_updated`: Timestamp of the last update

#### Vehicle Sensors

- **Entity ID**: `sensor.octopus_<account_number>_<device_id>_soc`
- **Description**: Latest vehicle state of charge (SoC) in percent
- **State Source**:
  - Primary: live device status (`stateOfCharge.value`)
  - Fallback: latest charging session (`stateOfChargeFinal`)
- **Unit**: `%`

- **Entity ID**: `sensor.octopus_<account_number>_<device_id>_battery_size`
- **Description**: Vehicle battery size reported by the provider
- **Unit**: `kWh`

**Note**: `SoC Change` and `SoC Limit` sensors were removed and are no longer created by the integration.

### Switches

#### Smart Charging Control
- **Entity ID**: `switch.octopus_<account_number>_<device_id>_smart_control`
- **Description**: Controls smart charging functionality for electric vehicles/charge points
- **Requirements**: Device must be connected and capable of smart control
- **Actions**:
  - Turn **ON** to enable smart charging (unsuspend device)
  - Turn **OFF** to disable smart charging (suspend device)
- **Attributes**:
  - `device_id`: Internal device identifier
  - `name`: Device name
  - `model`: Vehicle/charger model
  - `provider`: Device provider
  - `current_status`: Current device status
  - `is_suspended`: Whether device is suspended

#### Boost Charge
- **Entity ID**: `switch.octopus_germany_<account_number>_<device_id>_boost_charge`
- **Description**: Instant charge boost for immediate charging needs
- **Requirements**:
  - **Smart charging must be enabled** (Smart Charging Control switch = ON)
  - Device must support boost charging
  - Device must be in LIVE status
- **Availability**: Only appears when smart charging is active and device supports boost
- **Actions**:
  - Turn **ON** to start immediate boost charging
  - Turn **OFF** to cancel boost charging
- **Attributes**:
  - `device_id`: Internal device identifier
  - `boost_charge_active`: Whether boost charging is currently active
  - `boost_charge_available`: Whether boost charging is available
  - `current_state`: Current device state
  - `device_type`: Type of device (ELECTRIC_VEHICLES, CHARGE_POINTS)
  - `account_number`: Associated account

**Important**: The Boost Charge switch will only be available in Home Assistant when:
1. Smart charging is enabled for the device
2. The device supports smart control capabilities
3. The device is online and not suspended

Per-device entity IDs use the stable Octopus device UUID. Display names remain human-readable, so identical names do not cause entity collisions.

## Services

- `octopus_germany.refresh_intelligent_data`
- `octopus_germany.set_device_preferences`
- `octopus_germany.get_smart_meter_readings`
- `octopus_germany.export_smart_meter_csv`
- `octopus_germany.export_cost_report`
- `octopus_germany.submit_meter_readings`

Actions require a loaded entry and select the matching account or device.
With multiple entries, unknown or ambiguous devices are rejected; a raw
device UUID remains usable with one loaded entry even if not in current data.

See [Actions and Services](../../docs/ACTIONS_AND_SERVICES.md) for fields, response events, examples, and limitations. See [Electricity Cost Report](../../docs/COST_REPORT.md) for the cost model.

`octopus_germany.export_cost_report` retains its default cost CSV. With
`format: package`, one shared measurement fetch also produces an offline
formula XLSX and a quarter-hour measurement CSV, with two download links
and no additional cost CSV. Package `output_file` and `download_url` point
to the XLSX. The separate measurement-CSV service remains available.
Fields are available in Developer Tools > Actions. After updating, restart
Home Assistant and reload the browser to refresh action descriptions.
The valid agreement supplies the price zones (GO/STANDARD or Heat zones);
network NT/ST/HT is independent. Heat metering charges already included in
the contract standing charge are not added again.
Invoice totals show bold quantities and cost amounts. Network details
include consumption and consumption-weighted gross comparison/NT/ST/HT
prices in ct/kWh; prices remain blank for zero consumption or incomplete data.

## iMSys / SMGW-HAN

For direct HAN interface readings from an iMSys/SMGW meter, use this integration in parallel:

- [`TRON4R/ha-ppc-smgw-han`](https://github.com/TRON4R/ha-ppc-smgw-han)

Recommended split:

- `octopus_germany`: tariff/account/dispatch/control data plus read access to Octopus-stored historical consumption and meter data
- `ha-ppc-smgw-han`: direct local HAN meter telemetry

## Automation

[Octopus Intelligent Go mit EVCC](https://github.com/ha-puzzles/homeassistant-puzzlepieces/blob/main/use-cases/stromtarife/octopus-intelligent-go/README.md)

## Development and Validation

[![Hassfest](https://img.shields.io/github/actions/workflow/status/thecem/octopus_germany/hassfest.yaml?branch=main&label=Hassfest&logo=github&logoColor=white)](https://github.com/thecem/octopus_germany/actions/workflows/hassfest.yaml)
[![Catalog validation](https://img.shields.io/github/actions/workflow/status/thecem/octopus_germany/hacs.yaml?branch=main&label=catalog%20validation&logo=github&logoColor=white)](https://github.com/thecem/octopus_germany/actions/workflows/hacs.yaml)
[![Open issues](https://img.shields.io/github/issues/thecem/octopus_germany?label=open%20issues&color=41BDF5&logo=github&logoColor=white)](https://github.com/thecem/octopus_germany/issues)
[![Last commit](https://img.shields.io/github/last-commit/thecem/octopus_germany/main?label=last%20commit&color=41BDF5&logo=github&logoColor=white)](https://github.com/thecem/octopus_germany/commits/main)

Validation badges show workflow status, not certification or endorsement
by Home Assistant.

## Debugging

If you encounter issues, you can enable debug logging by adding the following to your `configuration.yaml`:

```yaml
logger:
  logs:
    custom_components.octopus_germany: debug
    custom_components.octopus_germany.octopus_germany: debug
    custom_components.octopus_germany.switch: debug
```

### Common Issues

#### DNS, API Limits and Statistics
- DNS timeouts mean the configured DNS server did not resolve the API host in
  time, not that the password is invalid. Check DNS/network connectivity if they
  recur; account polling retries on the next update.
- A second Home Assistant instance and manual exports increase API load and can
  contribute to `KT-CT-1199` (too many requests). The API's quota scope is not
  known. Statistics scans run at most every 30 minutes per integration entry;
  this does not slow SmartFlex polling. Page retries and backoff remain active.
- `missing` counts unavailable quarter-hour intervals, which may arrive later.
  It does not mean Recorder deleted data; cached intervals are retained.
- Recorder writes are journaled and checked in kWh. Unverified batches are
  retried, including after restarts, with their original sums. A mismatch logs
  the first timestamp, field and expected/received values and does not advance
  the successful checkpoint. Integration diagnostics show pending batch counts.

#### Boost Charge Switch Not Available
- **Cause**: Smart charging is not enabled or device doesn't support boost charging
- **Solution**:
  1. Ensure the Smart Charging Control switch is turned ON
  2. Check that your device supports smart control (appears in device attributes)
  3. Verify device is in LIVE status and not suspended

#### Token/Authentication Errors
- **Cause**: API token has expired or login credentials are invalid
- **Solution**: The integration automatically handles token refresh. If issues persist, try reloading the integration or re-entering credentials

#### No Devices Found
- **Cause**: No smart-capable devices connected to your Octopus account
- **Solution**: Ensure your electric vehicle or charge point is properly connected to Octopus Intelligent

### Debug Information
When reporting issues, please include:
- Home Assistant version
- Integration version
- Debug logs with sensitive information removed
- Device type and model (if applicable)

### API-Debug

If you need more information for API debug set in const:

`/config/custom_components/octopus_germany/const.py`

```yaml
LOG_API_RESPONSES = True
```
After restarting HA the API-Responses and additional information will be in debug log.


## Support

For bug reports and feature requests, please open an issue on the GitHub repository.
Before raising anything, please read through the [discussion](https://github.com/thecem/octopus_germany/discussions).
If you have found a bug or have a feature request please [raise it](https://github.com/thecem/octopus_germany/issues) using the appropriate report template.

## DeepWiki

[https://deepwiki.com/thecem/octopus_germany](https://deepwiki.com/thecem/octopus_germany)

## Sponsorship & Support

### ☕ Show Your Appreciation
This integration is developed and maintained in my free time. If you find it valuable and want to support its continued development, consider:

[![ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/K3K71LPRM2)
[![GitHub Sponsors](https://img.shields.io/badge/GitHub%20Sponsors-Sponsor-ea4aaa?logo=githubsponsors&logoColor=white)](https://github.com/sponsors/thecem)

GitHub Sponsors is now available. You can support the project through
GitHub Sponsors or Ko-fi.

Your support helps cover development time, testing infrastructure, and keeps the project actively maintained with new features and bug fixes.

### 🚀 Join the Community
- **Contributing**: Pull requests are welcome! Whether it's bug fixes, new features, or documentation improvements
- **New to Octopus Energy?**: Receive **150 €** as a bill credit when you sign up through [my referral link](https://octopusenergy.de/empfehlungen?referralCode=free-cat-744), subject to eligibility conditions.
- **Found a bug or have an idea?**: Check the [discussions](https://github.com/thecem/octopus_germany/discussions) or [open an issue](https://github.com/thecem/octopus_germany/issues)

Every contribution, whether code, feedback, or financial support, helps make this integration better for everyone!

## License

This project is licensed under the MIT License - see the LICENSE file for details.

## Disclaimer

This integration is not officially affiliated with Octopus Energy Germany. Use at your own risk.

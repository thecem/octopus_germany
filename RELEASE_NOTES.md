# Release Notes

## Version 0.0.213 (2026-12-26)

### Features

- Show the Module 1 daily net credit and gross deduction as a calculation
  detail, with the resulting credit highlighted like the Module 3 result.

### Fixes

- Fix Home Assistant translation validation by supplying options-dialog links
  through description placeholders.

If this integration helps you, a
[GitHub star](https://github.com/thecem/octopus_germany) is appreciated. Thank you!

### Maintenance

- Include a GitHub star link in future release notes.

## Version 0.0.212 (2026-12-26)

### Features

- Add an optional, read-only heat pump and inverter capability check with a
  reviewable, locally saved report and a voluntary GitHub issue template.
  No report is sent automatically; saved reports can be removed in options.
  Each device API request times out after 15 seconds.
- Show a monthly tariff and standing-charge subtotal in XLSX cost reports,
  before the separate network adjustment and grouped Module 1/3 effects.
  Highlight the network-cost breakdown and its signed Module 3 result, and
  label §14a savings and possible additional costs explicitly.

### Fixes

- Preserve both entity IDs and their settings when a legacy vehicle or charger
  entity has a duplicate UUID-based entry. Log a warning for manual review rather
  than deleting either entry; the legacy entry is not automatically reactivated.
- Generate an incomplete XLSX report instead of failing when the contract-start
  grid-fee baseline is missing.
- Avoid treating unexpected programming errors in optional standing-charge,
  Intelligent and grid-fee requests as ordinary network failures.

### Maintenance

- Group GraphQL queries and dynamic tariff helpers by functionality while
  retaining existing imports, and improve the integration documentation.
- Organize existing electricity, gas and SmartFlex sensors by domain, and
  separate report calculations, measurement and grid-fee processing, CSV and
  XLSX worksheet exports.
- Align Ruff's test-only rules with the project's pytest and unittest practices
  and enforce selected correctness and reliability rules in CI.

## Version 0.0.211 (2026-12-26)

### Fixes

- Avoid requesting vehicle-only preference fields from SmartFlex inverters.
- Isolate supply-specific smart-meter failures so they do not delay statistics
  for other supplies, while preserving provider-wide rate-limit backoff.

## Version 0.0.210 (2026-12-16)

### Compatibility and security

- Require Home Assistant 2026.12.2 or newer, which includes the critical
  security fixes for vulnerabilities in the `orjson` library.
- Update the development and regression-test environment to Home Assistant
  2026.12.2.

## Version 0.0.209 (2026-12-16)

### Fixes

- Allow manually removing a vehicle or charge point from Home Assistant after
  Octopus no longer returns it. Devices still present in the latest successful
  Intelligent data refresh cannot be removed this way.

## Version 0.0.208 (2026-12-06)

### Compatibility

- Integration entities now use names relative to their associated Home
  Assistant device. Displayed names may change and newly created entities may
  receive different default entity IDs. Existing entity IDs, unique IDs and
  custom entity settings remain unchanged.

### Fixes

- Stop the Intelligent Dispatching sensor's timer and unsubscribe its
  coordinator listener when the entity is removed or the integration unloads.
  The sensor continues to update every 30 seconds and on coordinator updates.
- Document integration removal and the handling of exported files and statistics.
- Scope account clients, coordinators and import diagnostics to the
  corresponding Home Assistant config entry while preserving account selection.
- Scope token refresh to each integration entry and stop it on unload or
  unsuccessful setup.
- Pin the GraphQL client dependency to the tested version 0.4.3.
- Run the test suite and enforce 100% config-flow coverage in GitHub Actions.
- Register actions independently of individual accounts and route meter
  submissions and device preferences to the matching account client.
  Actions now report an error when the account or device cannot be resolved
  unambiguously, or when no integration entry is loaded.
- Retry setup when the initial base-data poll fails for every account. After
  setup, a failed base poll marks coordinator-backed entities unavailable
  until the next successful poll instead of presenting stale data as current.
- Mark the grid-fee module and rate sensors unavailable after a failed base
  poll, and restore their availability after a successful refresh.
- Retry setup after a failed login rather than permanently failing the entry.
- Show an error when configuration finds no active account. Home Assistant
  retries setup if no usable account is currently available. Responses
  without account status remain supported.
- Validate credentials using an isolated token rather than reusing or
  replacing the running account's token. Report connection failures
  separately from ambiguous login errors and account-discovery failures.
- Improve setup, reconfiguration and options forms with contextual field
  descriptions and masked password input.
- Prevent duplicate entries for an email already used by another integration
  entry, including after credentials change. Existing unique IDs remain
  unchanged. Reject ambiguous reconfiguration requests without an entry ID.
- Include GitHub Sponsors alongside Ko-fi in every GitHub release and match
  release-note versions exactly when building the release body.

## Version 0.0.207 (2026-12-06)

### Fixes

- Avoid deprecated `DeviceInfo` unpacking when registering account devices,
  which Home Assistant plans to remove in 2027.12.

## Version 0.0.206 (2026-12-06)

### Fixes

- Correct electricity price sensor statistics by using the measurement state
  class without the monetary device class, while retaining the `€/kWh` unit.
  Home Assistant may prompt you once to fix or clear old statistics after the
  update. Existing historical statistics are not automatically deleted or
  corrected.
- Prevent large dynamic electricity price forecasts from exceeding the
  Recorder attribute limit. `rates` and `unit_rate_forecast` remain available
  live for cards, templates and automations, but are no longer recorded.

## Version 0.0.205 (2026-12-02)

### Fixes

- `electricity_latest_reading` now uses the newest valid, timestamped total
  import register (OBIS `1.8.0`) from the selected meter, rather than a tariff
  sub-register or export register. If none is available, the sensor is
  unavailable instead of reporting an unrelated value. Previously recorded
  incorrect long-term statistics are not automatically corrected.

## Version 0.0.204 (2026-11-07)

### Fixes

- Limit background statistics scans to once per 30 minutes, independently of
  frequent SmartFlex updates, to reduce API load when running multiple instances.
- Journal statistics batches before Recorder writes and replay unverified batches
  after failures or restarts without recalculating their original cumulative sums.
  Use an unconditional Recorder commit barrier to avoid reading old values while
  an import is already dequeued but still running. Keep read-back verification,
  report the first differing value, and read in kWh.
- Keep missing measurement intervals visible in diagnostics without treating
  delayed data alone as a warning. Invalid/conflicting data still triggers warnings.
- Report account connection/DNS/timeouts and expected smart-meter fetch failures
  without generic exception tracebacks. Start smart-meter error backoff when the
  request fails, rather than when a potentially long paginated fetch began.

## Version 0.0.203 (2026-11-05)

### Fixes

- Remove the obsolete config-flow `CONNECTION_CLASS` declaration to avoid
  the HA 2026.11 `CONN_CLASS_CLOUD_POLL` deprecation warning and remain
  compatible with its removal in HA 2027.5. Cloud polling continues to be
  declared by `iot_class` in the integration manifest.

## Version 0.0.202 (2026-11-05)

### Changes

- Publish `octopus_germany.zip` with each new GitHub release and configure
  Marketplace to install that asset. Package only tracked integration files
  with `manifest.json` at the archive root.
- Enable the native Marketplace download counter through GitHub release-asset
  downloads. The number reflects the selected release asset, not cumulative
  historical downloads or active Home Assistant installations.
- Preserve manifest-based tags, curated release sections, and supplemental
  auto-generated release notes.

## Version 0.0.201 (2026-11-05)

### Changes

- Require Home Assistant 2026.11.0 or newer and target 2026.11.0 in the
  development container and regression tests.
- Use HA's Probatio schemas and typed config-flow results for the 2026.11
  options and setup flows.
- Add Energy pricing and EV charging Marketplace categories and update
  English/German installation and HACS migration guidance. Retain `hacs.json`,
  bundled brand assets, and the existing catalog validation workflow.
- Make export download-link validity configurable in integration options:
  24 hours by default, from 1 to 168 hours. New settings apply to new exports;
  existing links retain their original expiry and filename-scoped token checks.
  Exports use the requested account's options even with multiple config entries.
- Clarify that cost reports cannot reliably reconstruct dynamic-tariff bills
  without actual historical interval prices.

## Version 0.0.200 (2026-10-31)

### Fixes

- Resolve Module 1 credit and Module 1/3 effective dates from explicit action
  inputs or the matching grid-fee schedule, and show each effective value and
  its source in the XLSX.
- Prorate the annual net Module 1 credit over eligible invoice days and show
  the day count, net credit, and gross deduction on the invoice sheet.
- Organize XLSX inputs as a vertical value/source overview and move contract
  baselines and schedule periods to a dedicated `Netzgrundlagen` sheet.
- Avoid requesting inverter preference modes from the GraphQL API, where the
  field can be null despite being declared non-null; keep mode data for
  vehicles and charge points (#133).
- Import `RestoreEntity` from Home Assistant's restore-state helper module
  (#134).

## Version 0.0.197 (2026-10-30)

### Fixes

- Make the contract-start network charge optional. When omitted, resolve the
  original contract's normal basis fee by network operator, agreement start
  year, and schedule validity period; missing or ambiguous values mark affected
  calculations incomplete. Explicit values, including zero, remain overrides.
- Record each resolved baseline and show schedule validity periods and basis
  values on the XLSX `Eingaben` sheet.

## Version 0.0.196 (2026-10-30)

### Fixes

- Use the matching grid-fee schedule's Module 1 annual net credit when the
  action leaves it blank. Keep missing credits unset instead of assuming zero;
  explicit action values, including zero, take precedence.
- Support optional `module1_start_date` (eligibility) and `module3_start_date`
  (effective date) in each schedule year as fallbacks for omitted action dates.
  Leave dates unset when neither source provides them.

## Version 0.0.195 (2026-10-26)

### Fixes

- Reconcile external electricity consumption statistics when Octopus delivers
  late or corrected quarter-hour readings. Preserve incomplete legacy hours,
  reject conflicting duplicates, and update later cumulative sums consistently.
- Persist the recent interval cache across restarts and prevent overlapping
  imports. Scan the last seven completed local days during normal updates and
  the last 30 completed days on the first run and once daily after 06:00 local
  time.

## Version 0.0.194 (2026-10-24)

### Fixes

- Exclude the combined electricity sensor's `price_combinations` forecast
  from Recorder history while preserving the live forecast, numeric price,
  and measurement unit. This prevents oversized state attributes from
  disrupting Recorder storage and long-term statistics.

## Version 0.0.193 (2026-10-14)

### Fixes

- Validate export download tokens in the integration view. Home Assistant
  2026.10's HTTP auth middleware does not recognize the integration's custom
  `?token=` query parameter, which caused valid export links to return `401`.

## Version 0.0.192 (2026-10-13)

### Maintenance

- Target Home Assistant 2026.10.1 in the development/test requirements;
  retain the separately declared minimum supported version.
- Initialize Home Assistant before validation imports in regression tests
  to match its 2026.10 Probatio/Voluptuous compatibility layer.
- Update checkout to Node-24-based v6 and pin workflow runners to Ubuntu
  24.04, preserving manifest-based tags and curated release notes.
- Include the integration's existing Home Assistant Brands icons locally
  so HACS branding validation does not require the remote brands fallback.

## Version 0.0.191 (2026-10-13)

### Improvements

- Show total consumption and consumption-weighted gross ct/kWh prices for
  the comparison network and NT/ST/HT in XLSX invoice details. Prices stay
  blank for zero consumption or incomplete data.
- Make monthly and overall invoice totals bold, including consumption
  and the numeric cost amount, without changing the cost calculation.

## Version 0.0.190 (2026-10-13)

### Changes

- Remove the redundant cost CSV from `format: package`: exports now contain
  only the offline XLSX and quarter-hour measurement CSV, with two download
  links. Package `output_file` and `download_url` point to the XLSX.
- Preserve the default cost-CSV mode and separate measurement-CSV service
  for existing automations. Previously exported files are not deleted.

## Version 0.0.189 (2026-10-13)

### Fixes

- Load and parse the optional grid-fee schedule in Home Assistant's executor,
  including the file-existence check, instead of blocking the event loop
  during cost exports. Existing schedule selection and warnings are preserved.

## Version 0.0.188 (2026-10-13)

### Fixes

- Fix an unsupported numeric selector step that caused Home Assistant to
  reject the action descriptions and hide all input fields. The normal
  annual grid-fee field accepts arbitrary decimal precision.

## Version 0.0.187 (2026-10-13)

### Features

- Add `format: package` to the cost-report service: one measurement fetch
  generates the existing cost CSV, an exact quarter-hour measurement CSV
  and an editable offline formula XLSX, with one notification containing
  three independently scoped download links.
- Use the valid contract price zones for GO/STANDARD or Heat, keep network
  NT/ST/HT independent, show monthly invoice lines and Module 1/3 effects,
  and support a documented current-year grid-fee comparison without
  double-counting the grid fee or Heat metering charges.
- Validate package interval coverage, invalid and duplicate measurements,
  including 92/100-slot daylight-saving days. Missing values stay blank and
  incomplete invoices are blocked; the default CSV service remains unchanged.

### Fixes

- Honor an explicitly entered zero VAT fallback instead of replacing it with
  19%, keeping Module 1 credits consistent with offline workbook formulas.

## Version 0.0.186 (2026-10-11)

### Features

- Load operator- and year-specific hourly grid-fee schedules from an optional
  JSON file, retain all 24 separate hourly entries and multiple validity
  periods, warn on missing or unmatched files, and use a file-based Module 1
  credit when no explicit annual amount is supplied.

## Version 0.0.185 (2026-10-11)

### Features

- Include applied net and gross grid-fee rates per tariff/time block in daily
  and monthly cost-report CSV rows.

## Version 0.0.184 (2026-10-11)

### Features

- Append calculation inputs, agreement pricing, and monthly API grid-fee data
  to cost-report CSVs for auditability.

## Version 0.0.183 (2026-10-11)

### Fixes

- Declare the Home Assistant HTTP integration as an after-dependency for the
  authenticated export download endpoint.

## Version 0.0.182 (2026-10-11)

### Documentation

- Describe the prefilled Module 3 rates and contract baseline as reference
  values from unnamed VNB price sheets rather than naming a specific operator.

## Version 0.0.181 (2026-10-11)

### Documentation

- Explain the contract-start net grid-fee baseline, adjustment formula, and
  regulatory context; clarify that 7.65 ct/kWh is only one VNB's reference.

## Version 0.0.180 (2026-10-11)

### Fixes

- Clarify the 2025 rate preset validity and remove a duplicate selector entry
  in the cost-report service schema.

## Version 0.0.179 (2026-10-11)

### Documentation

- Show a 2025 Module 3 rate array directly in the service-field description so
  it is visible in the Home Assistant action form.

## Version 0.0.178 (2026-10-11)

### Documentation

- Use one VNB's 2025 Module 3 price-sheet values and six daily intervals in the
  manual-rate service example.

## Version 0.0.177 (2026-10-11)

### Features

- Let users declare a Module 3 effective date and enter manual historical
  time-variable grid fees; use API time-variable rates even while the API module
  label remains MODULE_1, with explicit STANDARD grid-fee fallback reporting.

## Version 0.0.176 (2026-10-11)

### Features

- Apply API time-variable grid-fee rates from a customer-selected Module 3 date
  even if the API module label remains MODULE_1; accept manual historical rates
  and report explicit STANDARD grid-fee fallbacks.

## Version 0.0.175 (2026-10-11)

### Fixes

- Keep export download links on the current Home Assistant origin instead of
  embedding an internal container address.

## Version 0.0.174 (2026-10-11)

### Fixes

- Open export notification downloads in a new browser tab to prevent Home
  Assistant's frontend router from intercepting same-origin API links.

## Version 0.0.173 (2026-10-11)

### Fixes

- Make export links usable by direct browser navigation with file-scoped,
  expiring query tokens persisted in private Home Assistant storage.

## Version 0.0.172 (2026-10-11)

### Features

- Store generated CSV exports in a shared integration directory and create a
  persistent notification with an authenticated download link.

## Version 0.0.171 (2026-10-11)

### Fixes

- Convert API monthly standing charges to a daily rate on a `12 / 365` basis,
  then apply the actual number of billing-period days.

## Version 0.0.170 (2026-10-11)

### Fixes

- Write cost-report CSV numeric values with German decimal commas for reliable
  spreadsheet import alongside the semicolon delimiter.

## Version 0.0.169 (2026-10-11)

### Fixes

- Display cost-report Euro amounts to cents while preserving full internal
  precision and six decimal places for unit prices.

## Version 0.0.168 (2026-10-11)

### Features

- Add monthly cost summary rows with tariff/network breakdown, standing charge,
  Module 1 credit, and an explicit gross monthly total.

## Version 0.0.167 (2026-10-11)

### Fixes

- Format cost-report CSV consumption to three decimal places and prices/costs to
  six for readability while retaining full calculation precision.

## Version 0.0.166 (2026-10-11)

### Fixes

- Use the account's network operator and API-reported module, rate types, and
  validity periods for cost reports; support generic tariff labels and heat
  tariffs instead of assuming GO/Standard or manually entered Module 3 dates.

## Version 0.0.165 (2026-10-11)

### Features

- Add `octopus_germany.export_cost_report` to calculate monthly or yearly daily
  electricity costs by tariff block and export a detailed CSV with completeness
  flags.

## Version 0.0.164 (2026-10-11)

### Fixes

- Move agreement standing-charge fields to a separate lightweight query so the
  comprehensive account query stays below the OEG complexity limit.

## Version 0.0.163 (2026-10-10)

### Features

- Fetch agreement standing charges and expose net monthly amounts plus
  validity-dated gross rates in electricity agreement attributes.

## Version 0.0.162 (2026-10-10)

### Fixes

- Retry transient smart-meter API rate limits with bounded backoff and apply a
  shorter cooldown if the export still cannot proceed.

## Version 0.0.161 (2026-10-10)

### Fixes

- Throttle paginated smart-meter range requests to reduce Octopus API rate-limit
  failures and include the GraphQL error code/message in export errors.

## Version 0.0.160 (2026-10-10)

### Fixes

- Space paginated smart-meter range requests and expose the GraphQL error code,
  message, period, and resolution when a CSV export fails.

## Version 0.0.159 (2026-10-09)

### Fixes

- Classify each price combination from the active tariff slot, so GO and
  STANDARD periods are labeled separately within the same product.

## Version 0.0.158 (2026-10-09)

### Features

- Add today's grouped `price_combinations` schedule to the combined electricity
  price sensor, pairing tariff and Module 3 rates with their active intervals.

## Version 0.0.157 (2026-10-09)

### Fixes

- Add fixed-eight-decimal display attributes for combined electricity prices
  while retaining numeric attributes for calculations and automations.

## Version 0.0.156 (2026-10-09)

### Fixes

- Remove redundant `rates_by_type` attributes; retain raw `rates` and normalized
  Module 3 NT/ST/HT periods.

## Version 0.0.155 (2026-10-09)

### Fixes

- Deduplicate Module 3 rate and validity fields per tariff period, grouping its
  individual time intervals underneath while keeping the complete source arrays.

## Version 0.0.154 (2026-10-09)

### Fixes

- Show combined electricity prices at eight decimal places and use decimal
  arithmetic for the net grid-fee/VAT adjustment. Add normalized Module 3 NT/ST/HT
  rate attributes while retaining the complete source rate arrays.

## Version 0.0.153 (2026-10-09)

### Features

- Add a combined gross electricity-price sensor that applies the active variable
  grid-fee difference against the STANDARD baseline, using reported tariff VAT.
- Expose grid-fee periods grouped by OFFPEAK, STANDARD, and PEAK while retaining
  the original complete `rates` array.

## Version 0.0.152 (2026-10-09)

### Fixes

- Clarify that preference service YAML accepts either a Home Assistant device
  registry ID or the Octopus device UUID.

## Version 0.0.151 (2026-10-09)

### Fixes

- Clarify that the preference service dropdown selects a vehicle or charge
  point by its Home Assistant name and resolves the Octopus ID automatically.

## Version 0.0.150 (2026-10-09)

### Fixes

- Restrict the preference device dropdown to vehicle-specific plugged sensors,
  excluding the account service device.

## Version 0.0.149 (2026-10-09)

### Features

- Add a Home Assistant device dropdown for `set_device_preferences`, resolving
  the selected vehicle or charge point to its Octopus device ID while keeping
  UUID-based YAML calls compatible.

## Version 0.0.148 (2026-10-09)

### Fixes

- Send SmartFlex charging schedule target percentages as strings, restoring
  target SoC updates through `set_device_preferences`.
- Report failed preference updates when the API does not return a device
  confirmation, instead of silently treating an empty response as success.

## Version 0.0.147 (2026-10-08)

### Fixes

- Use the neutral `Electricity Meter` device model when meter type data is missing.

## Version 0.0.146 (2026-10-08)

### Fixes

- Expose the meter classification, raw API meter type, gateway flag, and
  classification source on register sensors.

## Version 0.0.145 (2026-10-08)

### Fixes

- Do not infer MME from `hasSmartMeterGateway: false`; classify a meter as MME
  only when the API explicitly reports `meterType: MME`.

## Version 0.0.144 (2026-10-08)

### Fixes

- Create register sensors only for OBIS codes with usable numeric readings;
  zero remains valid, and empty registers no longer create entities. Preserve
  each register's full history, classify meter devices as iMSys or MME, and fix
  the paginated meter query to use fields supported by its API type.

## Version 0.0.143 (2026-10-08)

### Fixes

- Remove the extra electricity meter-type entity while preserving per-meter register sensors for every meter with usable readings.

## Version 0.0.142 (2026-10-08)

### Fixes

- Combine plural and singular electricity meter records, preserve meters without internal IDs, and create a diagnostic meter entity even when register readings are not yet available.

## Version 0.0.141 (2026-10-08)

### Fixes

- Include distinct meters from both plural and legacy singular electricity meter fields so no meter is omitted from register discovery.

## Version 0.0.140 (2026-10-08)

### Fixes

- Create meter register sensors from the primary meter when the per-MeLo meter list is empty, and do not require a MALO number when valid OBIS readings are available.

## Version 0.0.139 (2026-10-08)

### Fixes

- Request the meter type from the per-MeLo electricity meter endpoint so MME meters are not mislabeled as Unknown when the endpoint supplies their type.

## Version 0.0.138 (2026-10-08)

### Fixes

- Stop repeated warnings for all-day grid-fee intervals supplied by Octopus Energy (OE). These are now DEBUG diagnostics with operator, module, rate and validity details, explaining fallback behavior and potentially incomplete API schedules without assuming a backend error. Grid-fee selection is unchanged.

## Version 0.0.137 (2026-10-08)

### Fixes

- Create meter register sensors only for OBIS codes with usable numeric readings, rather than creating empty import/export entities.
- Discover all reported OBIS registers, including tariff-specific `1.8.x`/`2.8.x` and other codes, and add newly populated registers on coordinator updates. Preserve existing `1.8.0`/`2.8.0` unique IDs; unknown register units are not assumed to be kWh.

## Version 0.0.136 (2026-10-08)

### Fixes

- Correct electricity meter labels using API gateway metadata: an mME with an SMGW is shown as iMSys, while meters without type information are no longer assumed to be smart meters. Historical meters and their register readings remain available.
- Use consistent meter type labels in electricity price and consumption sensor attributes.

## Version 0.0.135 (2026-10-03)

### Improvements

- Discover all current and historical electricity meters per MeLo and paginate all available 1.8.0/2.8.0 register readings for their per-meter sensors.

## Version 0.0.134 (2026-10-03)

### New Features

- Added per-meter cumulative import (OBIS 1.8.0) and export (OBIS 2.8.0) energy sensors, with meter identity, active agreement status and the 20 most recent readings in attributes.

## Version 0.0.133 (2026-09-21)

### Fixes

- Treat OE `00:00:00` to `00:00:00` grid-fee entries as fallbacks so specific PEAK and OFFPEAK intervals remain active.
- Log a diagnostic warning when OE provides an all-day fallback interval.

## Version 0.0.132 (2026-09-20)

### Fixes

- Updated the electricity price sensor locally at Heat and other Time-of-Use tariff boundaries instead of waiting for the next coordinator poll.

## Version 0.0.131 (2026-09-20)

### Improvements

- Refreshed both OEG Kraken schema snapshots from the live endpoint. The schema now contains 2,201 types and 204 query fields, including 27 newly exposed queries compared with the previous snapshot.
- Verified that all GraphQL fields required by the integration remain available after the schema update.
- Kept agreement history attributes available even when no agreement is currently valid.
- Corrected documentation for UUID-based entity IDs, token refresh timing, GraphQL endpoints and complete CSV service parameters.

## Version 0.0.130 (2026-09-20)

### Improvements

- The electricity price sensor now exposes all agreements returned by OE, including past, active and scheduled entries, in its `agreements` attribute.
- Agreement attributes include active, revoked and terminated status, validity dates, and every available Time-of-Use price tier.
- Gross and net prices are retained in cents per kWh and normalized to EUR per kWh, together with the API-provided VAT percentage and price validity.

## Version 0.0.129 (2026-09-20)

### New Features

- Added a diagnostic sensor for the section 14a module reported by the OE backend.
- Added a variable grid fee sensor showing the currently active grid fee component in EUR/kWh, with rate type, validity, next change, grid operator and full daily schedule attributes.
- Successful variable grid fee responses are cached per local day; tariff boundary changes are calculated locally without additional API requests.
- Added a separate introspection schema snapshot for the OE backend; the existing OEG Kraken schema remains unchanged because the endpoints expose different Query roots.

### Notes

- A reported `MODULE_1` value is exposed without assuming that optional module 3 billing has been selected. The accompanying grid fee schedule is shown as data supplied by OE.

## Version 0.0.128 (2026-09-20)

### Improvements

- CSV exports now load smart-meter data through paginated monthly range queries instead of issuing one request per day.
- Added timezone-correct range boundaries, including daylight-saving transitions, and retained OE source, quality, device and register metadata for future diagnostics.
- Yearly exports are split into bounded monthly requests while preserving the existing CSV layouts and resolutions.
- CSV service responses now summarize measurement source, quality and optional meter/register IDs. Missing IDs are reported neutrally because live property measurements can omit them even when OE marks their quality as actual.

## Version 0.0.127 (2026-09-20)

### Fixes

- Report 15-minute smart-meter API failures and rate limits as temporary errors instead of incorrectly claiming that the requested period contains no readings.
- Stop CSV exports immediately during smart-meter API backoff and avoid duplicate integration tracebacks for expected service validation errors.

## Version 0.0.126 (2026-09-14)

### Fixes

- Fixed the Smart Control and related Intelligent entities so their stable `unique_id` uses the Octopus device UUID instead of the display name. Multiple vehicles with the same name are now independently represented and controlled.
- Prevented charging sessions for same-named devices from being associated with the wrong vehicle.
- Added an upgrade migration that reuses existing Home Assistant entity IDs where the legacy device name is unambiguous; reinstalling the integration is not required.
- When multiple devices intentionally share a display name, Home Assistant may retain an `_2` suffix on the human-readable `entity_id`. This does not indicate a device collision: UUID-based `unique_id` values keep the entities and commands separate.

## Version 0.0.125 (2026-09-11)

### New Features

- Added selectable smart-meter CSV resolution: 15-minute or hourly readings.
- Kept `wide` as the default layout and included layout plus resolution in generated filenames.
- Added UTF-8 BOM output for better spreadsheet compatibility with German CSV settings.

## Version 0.0.124 (2026-09-11)

### Fixes

- Fixed undefined Smart Meter fallback dates and removed dead session code.
- Removed duplicate binary sensor attributes and unused product validity variables.
- Removed the remaining unused duplicate tariff calculation methods from the sensor module.
- Split authentication, GraphQL query documents, and normalized coordinator contracts into dedicated modules.
- Moved shared electricity and gas agreement normalization out of the config-entry lifecycle.

## Version 0.0.122 (2026-09-10)

### Fixes

- Fixed the local-time bug in forecast rate evaluation so price calculations respect the configured HA timezone instead of UTC-only offsets.
- Prevented the intelligent merge listener from resetting the base coordinator refresh timer, which caused the 30-minute poll to be rearmed every 3 minutes.
- Removed deprecated `via_device` device metadata so device registration remains compatible with current Home Assistant versions.
- Broadened recent smart-meter date checks to include the previous two days, covering the delayed publication window that caused warnings and stale consumption sensors.
- Kept smart-charging session sensors reading the live coordinator state instead of stale initialization snapshots.
- Corrected JWT expiry comparisons to use timezone-safe epoch values consistently across refresh checks.

## Version 0.0.121 (2026-09-07)

### Fixes

- Compare product validity timestamps as timezone-aware instants instead of ISO strings.
- Keep scheduled JWT refreshes alive after transient refresh failures.

## Version 0.0.120 (2026-09-07)

### Fixes

- Fixed the price sensor startup failure caused by the local-time refactor missing the UTC forecast clock.
- Fixed JWT expiry checks to use timezone-independent POSIX time.
- Updated smart-charging session sensors from current coordinator data instead of a load-time snapshot.

## Version 0.0.119 (2026-09-07)

### Fixes

- Evaluated local Time-of-Use tariff windows using Home Assistant's configured timezone instead of UTC.
- Fixed active tariff slot attributes during daylight-saving time.

## Version 0.0.118 (2026-09-05)

### Fixes

- Suppressed misleading missing-electricity-product warnings for active accounts that only have a gas or other ledger.

## Version 0.0.117 (2026-09-05)

### Fixes

- Kept account discovery working when the API does not support the optional account status field.
- Restored Intelligent device entities when the account exposes EV devices but product capability data is incomplete.
- Added backoff for repeated 15-minute smart-meter endpoint failures such as HTTP 502 responses.

## Version 0.0.116 (2026-09-04)

### Fixes

- Fixed meter-reading submissions by including the owning `accountNumber` in the mutation input.
- Removed the fabricated `TEST_PRODUCT` fallback when no electricity product is available.
- Filtered terminal accounts from polling and preferred an active electricity account as primary.
- Added three-hour backoff and recovery handling for smart-meter server failures.

## Version 0.0.115 (2026-09-04)

### Fixes

- Triggered an immediate Intelligent refresh after successful device-preference updates.
- Reused the shared refresh helper for consistent account filtering.

## Version 0.0.114 (2026-09-04)

### Fixes

- Fixed Time-of-Use product processing after Ruff-style list-comprehension cleanup.
- Verified startup with the configured account and restored sensor creation.

## Version 0.0.113 (2026-09-04)

### New Features

- Added `octopus_germany.refresh_intelligent_data` for on-demand device and dispatch refreshes.

## Version 0.0.112 (2026-09-04)

### Fixes

- Explicitly gated device, dispatch, and smart-control entities on detected Intelligent tariff capability.
- Prevented cached device data from exposing Intelligent entities for standard tariffs.

## Version 0.0.111 (2026-09-04)

### Fixes

- Changed the default base polling interval from one minute to 30 minutes to reduce API traffic.
- Kept the Intelligent polling default at three minutes and both intervals configurable.

## Version 0.0.110 (2026-09-04)

### Fixes

- Prevented the separate Intelligent refresh from repeating meter-reading requests.
- Kept electricity and gas meter readings exclusively on the base data refresh.

## Version 0.0.109 (2026-09-04)

### Fixes

- Prevented the Intelligent coordinator from repeating electricity and gas meter reading requests.
- Kept meter readings on the base coordinator while Intelligent updates focus on device and dispatch data.

## Version 0.0.108 (2026-09-04)

### Fixes

- Smart-meter readings are now requested only when the account reports smart-meter support.
- Fixed the timezone-safe previous-day date calculation used by the reduced reading query.

## Version 0.0.107 (2026-09-04)

### Fixes

- Reduced smart-meter polling during account refresh to one previous-day query instead of probing five dates.
- Kept the existing previous-day V2 fallback for accounts where the primary reading query has no data.

## Version 0.0.106 (2026-09-04)

### Fixes

- Disabled schema exploration and multi-date smart-meter probing by default to reduce startup API traffic.
- Kept the explicit schema exploration code available for debugging.

## Version 0.0.105 (2026-09-04)

### Fixes

- Fixed missing normalized electricity and gas meter variables during account processing.
- Verified the integration startup with a configured Home Assistant account.

## Version 0.0.104 (2026-09-04)

### Fixes

- Fixed runtime errors in account normalization after meter data extraction.
- Electricity and gas meter readings now use the normalized meter objects correctly.

## Version 0.0.103 (2026-09-04)

### New Features

- Added a configurable Intelligent polling interval (1-60 minutes) to integration options.

## Version 0.0.102 (2026-09-04)

### New Features

- Added an optional three-minute Intelligent data coordinator for accounts with detected Intelligent tariff support.
- Merged Intelligent device and dispatch updates into the existing entity data coordinator for compatibility.

## Version 0.0.101 (2026-09-04)

### Fixes

- Validated the comprehensive, smart-meter, and property schema queries against the current OEG GraphQL endpoint.
- Updated property schema exploration to use `electricityMalos` and `gasMalos` with `MaLo.meters`.

## Version 0.0.100 (2026-09-04)

### Fixes

- Updated electricity and gas meter queries for the current OEG GraphQL schema.
- Read `meloNumber` from `Meter` objects returned through `MaLo.meters`.
- Kept compatibility with older responses that used a singular `meter` field.

## Version 0.0.99 (2026-09-04)

### New Features

- Added a configurable polling interval (1-60 minutes) to the integration options.
- Added tariff capability detection and conditional Intelligent-/dispatch data queries.

## Version 0.0.98 (2026-07-18)

### 🎉 New Features

#### EV Active Power Sensor
- Added `sensor.octopus_<account_number>_<vehicle_name>_active_power` for EV devices.
- Exposes the live `SmartFlexVehicleStatus.activePower` value as charging power in kW.
- The sensor is read-only and updates with the current vehicle status.

## Version 0.0.97 (2026-07-18)

### 🎉 New Features

#### Meter Reading Submission Service
- Added `octopus_germany.submit_meter_readings` to submit gas or electricity meter readings back to the OE API.
- Supports both a single-reading helper mode and a JSON list of register readings.
- Service responses are returned in Home Assistant and mirrored via the `octopus_germany_meter_readings_submission_result` event.

### ℹ️ API Details
- The OE write mutation uses `readingDate` plus register values, not per-reading timestamps.
- Electricity and gas submissions are routed to the corresponding OE mutation automatically.

## Version 0.0.96 (2026-06-10)

### 🔧 Fixes

#### Service Response in Home Assistant Actions UI
- `get_smart_meter_readings` and `export_smart_meter_csv` are now registered as
  response-capable services (`SupportsResponse.ONLY`).
- The returned data is visible directly in the **Actions** window in Home Assistant,
  in addition to the existing fired events
  (`octopus_germany_smart_meter_readings_result` and `octopus_germany_csv_export_result`).

---

## Version 0.0.95 (2026-06-08)

### 🎉 New Features

#### Plugged-In Binary Sensor (pro Device)
- **Neuer Sensor**: `binary_sensor.octopus_<account_number>_<device_name>_plugged`
- Zeigt an, ob das Fahrzeug eingesteckt ist — **jedoch nur zuverlässig wenn Smart Control aktiviert ist**

##### Wie der Sensor funktioniert
Die Octopus-API liefert kein dediziertes `isPlugged`-Feld für Fahrzeuge.
Der Sensor leitet den Steckstatus aus zwei API-Feldern ab:

| `isSuspended` | `currentState` | Sensor-Zustand |
|---|---|---|
| `true` (Smart Control aus) | beliebig | `unknown` — nicht zuverlässig bestimmbar |
| `false` | `SMART_CONTROL_NOT_AVAILABLE` | `off` — nicht eingesteckt / nicht zuhause |
| `false` | alles andere | `on` — eingesteckt, Smart Control bereit |

> **Wichtig:** Wenn Smart Control manuell deaktiviert ist (`isSuspended = true`),
> kann die API nicht zwischen „eingesteckt aber pausiert" und „abgesteckt" unterscheiden.
> Der Sensor gibt in diesem Fall `unknown` zurück.

### 🔧 Korrekturen am Plugged-Sensor
- Mapping auf korrekte `SmartFlexDeviceState`-Enum-Werte umgestellt
  (vorher fehlerhafte String-Hints wie `"PLUGGED"`, `"CHARGING"` die die API nie liefert)
- `SMART_CONTROL_OFF` korrekt auf `unknown` gesetzt statt fälschlicherweise `on`
- Lifecycle-Guard: Bei `current != LIVE` liefert der Sensor ebenfalls `unknown`

### ℹ️ Bekannte API-Einschränkungen (Stand 2026-06)

Nach vollständiger Schema-Introspection der OEG-Kraken-API wurden folgende Felder
gesucht und **nicht gefunden bzw. nicht nutzbar**:

| Feature | Status |
|---|---|
| **Odometer / Kilometerstand** | ❌ Nicht vorhanden — weder in `SmartFlexVehicle` noch anderswo |
| **GPS-Koordinaten** | ❌ `locationLatitude`/`locationLongitude` existieren nicht für Fahrzeug-Statustypen |
| **Dispatch-Standort** | ⚠️ `completedDispatches.meta.location` ist ein einfacher String, kein Koordinatenobjekt |
| **Ziel-SoC (`upperSocLimit`)** | ⚠️ Im Schema definiert, liefert für VW ID.4 aktuell `null` — Provider übermittelt diesen Wert nicht |
| **`isPlugged` als Boolean** | ❌ Nur für `BatteryDeviceType` (Hausspeicher) vorhanden, nicht für Fahrzeuge |

## Version 0.0.94 (2026-06-07)

### 🎉 New Features

#### Plugged-In Binary Sensor
- **New Sensor**: `binary_sensor.octopus_<account_number>_<device_name>_plugged`
  - Per-device plugged-in state derived from SmartFlex `status.currentState`
  - Uses robust state hint mapping (`PLUGGED`, `CHARGING`, `FINISHED`, `SMART_CONTROL`)
  - Adds transparent debug attributes (`current_state`, `current`, `is_suspended`, `plugged_in_inferred`)

### 🔧 Improvements

#### Dispatch Location Clarification
- Confirmed `completedDispatches.meta.location` is exposed by API as `String`
- Clarified this is not a coordinate payload (`latitude`/`longitude`) in the current dispatch metadata path

## Version 0.0.93 (2026-06-07)

### 🎉 New Features

#### Vehicle Data Sensors
- **New Sensor**: `sensor.octopus_<account_number>_<device_name>_soc`
  - Per-vehicle state of charge (SoC) in `%`
  - Uses live status data (`stateOfCharge.value`) when available
  - Falls back to latest charging session (`stateOfChargeFinal`) if needed

- **New Sensor**: `sensor.octopus_<account_number>_<device_name>_battery_size`
  - Per-vehicle battery size in `kWh`

### 🔧 Improvements

#### GraphQL / API Compatibility
- Fixed SmartFlex status query to use inline fragments for type-specific fields
  - `SmartFlexVehicleStatus`
  - `SmartFlexChargePointStatus`
- Fixed `stateOfCharge` query shape to match API type `DecimalReading`
  - now queried as `stateOfCharge { value timestamp }`

#### Sensor Robustness
- Prevented coordinator listener crashes when `charging_sessions` is `null`
- Added defensive handling for missing/partial device and session payloads

### ❌ Removed

- Removed `SoC Change` sensor (`..._soc_change`)
- Removed `SoC Limit` sensor (`..._soc_limit`)

Reason:
- These values are not reliably provided by all providers/devices and caused confusion (`Nicht verfügbar`) in normal operation.

### 📝 Documentation Updates

- Updated both README files to document current vehicle sensors (`SoC`, `Battery Size`)
- Removed documentation for `SoC Change` and `SoC Limit`

### ⚙️ Release Automation

- Updated release workflow in `.github/workflows/tag-and-release.yaml`
  - Releases now use the matching section from `RELEASE_NOTES.md` as primary content
  - Auto-generated GitHub notes are appended as additional context
  - Fallback to auto-generated notes remains in place if a matching version section is missing

Result:
- New features and removals are now reliably visible in GitHub releases.

## Version 0.0.66 (2025-11-22)

### 🎉 New Features

#### Smart Charging Sessions Tracking
- **New Sensor**: `sensor.octopus_<account>_smart_charging_sessions`
  - Tracks smart charging sessions for Octopus SmartFlex rewards (30€/month with ≥5 smart charges)
  - Shows current month count and progress toward reward eligibility
  - Attributes include: session history, energy totals, qualified months, rewards earned
  - Auto-filters SMART vs BOOST charging types

#### Smart Meter Readings
- **New Sensor**: `sensor.octopus_<account>_previous_accumulative_consumption_electricity`
  - Displays previous day's total electricity consumption from smart meter
  - Hourly breakdown in attributes for detailed analysis
  - Persistent state restoration on Home Assistant restart
  - Auto-updates when smart meter data becomes available (typically 2+ days lag)

- **New Service**: `octopus_germany.get_smart_meter_readings`
  - Fetch historical smart meter data for any date (YYYY-MM-DD format)
  - Useful for backfilling data or analyzing specific periods
  - Results available via event: `octopus_germany_smart_meter_readings_result`

#### Device Organization
- **Service Device Grouping**: All entities now grouped under single service device per account
  - Device name: "Octopus Energy Germany (A-xxxxxxx)"
  - Type: SERVICE (cloud service, not hardware)
  - Configuration link to https://my.octopusenergy.de/
  - Cleaner device registry - no more scattered entities

### 🔧 Improvements

#### API Enhancements
- Added comprehensive GraphQL schema exploration (54,000+ lines)
- New charging sessions query with device type filtering
- Smart meter readings query with property-based filtering
- Multiple date range testing for data availability
- Enhanced error handling with detailed logging

#### Token Management
- Fixed token refresh logic to clear expired tokens before login
- Improved retry mechanism with exponential backoff
- Better handling of concurrent token refresh attempts
- Restored previous token on complete login failure

#### Code Quality
- All 22 entities now have consistent `device_info` property
- Proper use of `DeviceEntryType.SERVICE` enum
- Improved typing with `RestoreEntity` for persistent sensors
- Cleaner imports and consistent code formatting
- Fixed `OctopusGermanyOptionsFlow` initialization

### 📝 Configuration Changes

#### New Constants
- `EXPLORE_SCHEMA_ONCE`: Control schema exploration (debug feature)
- Service constants for smart meter readings:
  - `SERVICE_GET_SMART_METER_READINGS`
  - `ATTR_DATE`
  - `ATTR_PROPERTY_ID`

#### Updated Services Definition
- Added `get_smart_meter_readings` service configuration
- Includes validation for date format (YYYY-MM-DD)
- Optional property_id (uses first property if not specified)

### 🐛 Bug Fixes

- **Device Status Sensor**: Now properly filters by device_id (previously showed only first device)
- **Binary Sensor**: Added missing `device_info` property
- **Switches**: Added missing `device_info` property
- **Options Flow**: Fixed initialization to accept config_entry parameter correctly
- **Formatting**: Cleaned up line wrapping and improved readability

### 📖 Documentation Updates

- Updated README with:
  - Smart charging sessions sensor documentation
  - Smart meter readings sensor and service documentation
  - Device grouping explanation
  - Service examples and automation ideas
- Added detailed attribute descriptions for new sensors
- Clarified data availability timelines (smart meter data lag)

### 🔄 Migration Notes

**Automatic Migration** (no action required):
- Existing entities will automatically be grouped under service device on next HA restart
- All entity IDs remain unchanged
- Historical data is preserved

**New Functionality**:
- Smart charging sessions: Automatically created if you have SmartFlex devices
- Smart meter readings: Automatically created if you have electricity service
- Service device: Visible in Devices & Services after restart

### 🎯 Requirements

- Home Assistant 2024.1.0 or newer
- Python 3.11 or newer
- `python-graphql-client==0.4.3` (unchanged)

### 📊 Statistics

- **New Sensors**: 2 (Smart Charging Sessions, Smart Meter Readings)
- **New Services**: 1 (Get Smart Meter Readings)
- **Code Changes**: ~2,500+ lines added/modified
- **Files Changed**: 9 core files
- **Device Info Coverage**: 100% (22/22 entities)

### 🙏 Acknowledgments

Thanks to all users providing feedback and testing the integration!

### 📞 Support

For issues or questions:
- GitHub Issues: https://github.com/thecem/octopus_germany/issues
- Discussions: https://github.com/thecem/octopus_germany/discussions

---

## Previous Releases

### Version 0.0.65 (2025-11-22)

**Note**: Version 0.0.65 was released on GitHub with partial features.
Version 0.0.66 completes the implementation with all features fully documented.

### Version 0.0.64 (2025-09-22)

**Highlights**
 - Fix: Boost Charge switch could become unavailable due to independent coordinator using an expired JWT. The boost switch now uses the main coordinator and shared token handling.
 - Fix: Restored `boost_charge_active` and `boost_charge_available` attributes on the Boost Charge switch.
 - Cleanup: Removed remnants of deprecated `set_vehicle_charge_preferences` service and consolidated to `set_device_preferences`.
 - Docs: Updated `custom_components/octopus_germany/README.md` and added `TECHNICAL_NOTES.md` describing architecture, token management, and availability rules for the boost switch.
 - Repository: Rebased local `main` onto `origin/main` to reconcile divergent branches.

**Notes for integrators**
 - Boost Charge switch availability depends on the device being LIVE, not suspended, and supporting smart control/smart charging on the account.
 - If you maintain CI or local clones, consider choosing a default pull behavior to avoid repeated hints from Git. Example to set rebase as default:

  git config pull.rebase true

**Contact**
 - For questions or if you observe regressions, open an issue or attach logs from your Home Assistant instance.

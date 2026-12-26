# Octopus Germany Integration - Technical Documentation

Current user-facing references are [README.md](README.md), [Actions and Services](docs/ACTIONS_AND_SERVICES.md), and [Electricity Cost Report](docs/COST_REPORT.md). This file is maintainer-oriented; public service behavior belongs in those pages.

## Bronze-oriented review

This is a working evidence checklist, not an official Home Assistant quality
rating. See the [Home Assistant Bronze rules](https://contributors.home-assistant.io/core/quality-scale/rules/#bronze).

| Rule | Evidence or remaining review |
|---|---|
| action-setup | `__init__.py` registers actions in `async_setup`. |
| appropriate-polling | **Open:** The existing options flow exposes polling intervals, whereas the [Bronze rule](https://contributors.home-assistant.io/core/quality-scale/appropriate-polling/) requires a developer-selected interval rather than a config-flow field. Removing those controls changes existing user experience and needs a compatibility decision. [Kraken's GB API guidance](https://developer.oegb-kraken.energy/guides/graphql/api-basics/#usage-constraints) describes query complexity, hourly points and per-field limits, but does not establish applicable German account limits. Supplier confirmation is still needed. |
| brands | The README links to the existing `octopus_germany` assets in Home Assistant Brands. |
| common-modules | Coordinator and entity base are in `coordinator.py` and `entity.py`. |
| config-flow | UI flows and field descriptions are in `config_flow.py` and `strings.json`. |
| config-flow-test-coverage | CI measures statement coverage for `config_flow.py` at 100%, including error and recovery tests. |
| dependency-transparency | Both pinned releases have public source and are on PyPI. [python-graphql-client 0.4.3](https://github.com/prodigyeducation/python-graphql-client/blob/v0.4.3/.github/workflows/pythonpublish.yml) defines a public build/publish workflow. [XlsxWriter 3.2.9](https://github.com/jmcnamara/XlsxWriter/tree/RELEASE_3.2.9/.github/workflows) has public test workflows, but its PyPI build/publish provenance is not established by these workflows. |
| docs-actions | [Actions and services](docs/ACTIONS_AND_SERVICES.md). |
| docs-conditions | The README explains use of Home Assistant's standard conditions. |
| docs-high-level-description | The README describes the service and its capabilities. |
| docs-installation-instructions | The README includes prerequisites and installation steps. |
| docs-removal-instructions | The README describes removal and retained exports. |
| docs-triggers | The README explains use of Home Assistant's standard triggers. |
| entity-event-setup | Timers examined in binary and electricity sensors are registered after entity setup and cancelled on removal; review any new subscriptions. |
| entity-unique-id | Entity classes define unique IDs; continue checking new entities and migrations for collisions. |
| has-entity-name | Coordinator-backed entities inherit the setting from `OctopusEntity`. |
| runtime-data | Config-entry resources are stored in `entry.runtime_data`. |
| test-before-configure | The config flow validates login and account discovery. |
| test-before-setup | Setup performs coordinator first refreshes and handles unavailable accounts. |
| unique-config-entry | The config flow checks reserved unique IDs and existing entry email addresses. |

## Architecture Overview

### Core Components
- **Base Coordinator**: Account, tariff, meter and optional grid-fee data using `DataUpdateCoordinator`
- **Intelligent Coordinator**: Optional device and dispatch polling for eligible accounts
- **API Client** (`octopus_germany.py` plus `api/` mixins): Handles GraphQL authentication, token refresh, and endpoint-specific API calls
- **GraphQL documents** (`api/graphql/`): Grouped by account, device, meter, grid-fee, and diagnostic functionality. `api/queries.py` retains the historical imports.
- **Tariffs**: Dynamic forecast pricing is isolated in `tariffs/dynamic.py`; common and time-of-use helpers remain in `tariff.py`, which retains the existing imports.
- **Domain sensors**: `electricity/sensors.py`, `gas/sensors.py`, and `smartflex/` contain the existing electricity, gas, and SmartFlex device entities. Historical `entities/` imports remain available.
- **Reports** (`reports/`): Calculations, measurement preparation, grid-fee
  resolution, CSV, XLSX workbook generation and independent worksheet writers
  are separated. `cost_report.py` and `cost_report_export.py` retain the
  historical imports.
- **Entity migration** (`entity_migration.py`): Handles legacy device identities separately from setup while preserving registry customizations.
- **Account device** (`entity.py`): Supplies the same service-device metadata to electricity, gas, charging, and device sensors.
- **Platforms**: binary_sensor, sensor and switch consume the shared coordinator data
- **Token Management**: Automatic refresh with 50-minute intervals, robust error handling

The public API schemas expose inverter and heat-pump types, but this alone does
not establish access for a particular account or add new device functionality.
Confirm authenticated access before implementing type-specific entities.

### Key Implementation Details

#### GraphQL Endpoints and Schemas

- **Kraken API**: `https://api.oeg-kraken.energy/v1/graphql/`
   - Schema snapshot: `custom_components/octopus_germany/oeg_graphql_schema.yaml`
- **OE Backend API**: `https://api.backend.octopusenergy.de/v1/graphql/`
   - Used for `variableGridFees` and authenticated with the shared Kraken token
   - Schema snapshot: `custom_components/octopus_germany/oe_backend_graphql_schema.json`
- The customer portal proxies these endpoints through separate same-origin routes. Integration code calls the upstream APIs directly and never forwards browser cookies.

#### Token Management & Authentication
- **Shared Token Strategy**: Each config entry owns its client and coordinators in `entry.runtime_data`; its platforms use those coordinators.
- **Auto-Refresh**: Background task refreshes tokens every 50 minutes
- **Error Handling**: Authentication and scheduled refresh paths handle transient failures; do not assume a fixed retry count across endpoints.
- **GraphQL Clients**: `_get_graphql_client()` for Kraken and `_get_oe_backend_graphql_client()` for OE backend operations, both using shared authentication

#### Data Flow Architecture
```
API Client (octopus_germany.py)
    ↓ (GraphQL + Token Management)
Base Coordinator + optional Intelligent Coordinator
    ↓ (Shared Data)
├── Binary Sensor (intelligent dispatching)
├── Sensors (price, balance, meter readings, device status)
└── Switches (device suspension, boost charge)
```

#### Critical Implementation Rules

1. **Coordinator Access Pattern**:
   ```python
   # CORRECT - All platforms must use this pattern
   coordinator = entry.runtime_data.coordinator

   # WRONG - Never create separate coordinators inside platforms
   # coordinator = SeparateCoordinator(hass, client, account)
   ```

2. **Token Sharing**:
   - Never create separate GraphQL clients in platform entities
   - Use the API client's endpoint-specific GraphQL client; platform entities must not create clients
   - Let the main API client handle all token management

3. **Data Structure**:
   ```python
   coordinator.data = {
       "account_number": {
           "devices": [...],
           "products": [...],
           "planned_dispatches": [...],
           # ... other account data
       }
   }
   ```

#### Switch Platform Specifics

##### Device Suspension Switches
- Created for each device in coordinator data
- Uses `change_device_suspension()` API method
- Pending state management with 5-minute timeout

##### Boost Charge Switches
- **CRITICAL**: Only available when Smart Charge is enabled
- Created only for devices with `deviceType` in `["ELECTRIC_VEHICLES", "CHARGE_POINTS"]`
- Uses GraphQL `updateBoostCharge` mutations
- **Availability Logic**:
  ```python
  # Device must be LIVE and either:
  # - SMART_CONTROL_CAPABLE, OR
  # - Already in BOOST state, OR
  # - Currently BOOST_CHARGING
  is_available = (
      current == "LIVE" and
      (has_smart_control or has_boost_state or has_boost_charging) and
      not is_suspended
  )
  ```

#### Services

The active service IDs are:

- `refresh_intelligent_data`
- `set_device_preferences`
- `get_smart_meter_readings`
- `export_smart_meter_csv`
- `export_cost_report`
- `submit_meter_readings`

Schemas, inputs, response events, and user examples are maintained in [Actions and Services](docs/ACTIONS_AND_SERVICES.md).

##### set_device_preferences
- **Current Service**: Uses new SmartFlexDeviceInterface API
- **Parameters**: device_id, target_percentage (20-100%), target_time (04:00-17:00)
- **GraphQL Mutation**: `setDevicePreferences`
- **Validation**: Time format handling, percentage validation

##### ~~set_vehicle_charge_preferences~~ (DEPRECATED)
- **Status**: Completely removed as of v0.0.61
- **Replacement**: Use `set_device_preferences` instead
- **Migration**: Users must update automations to use device_id instead of account-level settings

#### Error Handling Patterns

1. **Token Expiry**:
   - Automatic retry with fresh token
   - Graceful degradation to cached data
   - User notification via logs

2. **GraphQL Errors**:
   - Parse error messages from response
   - Raise `HomeAssistantError` with user-friendly messages
   - Log technical details for debugging

3. **API Rate Limiting**:
   - Smart-meter range exports paginate monthly ranges and apply bounded delays/retries for API rate-limit responses.
   - Coordinator polling intervals are configurable; avoid adding per-entity API requests.

#### Testing & Validation

##### Critical Test Scenarios
1. **Token Expiry Recovery**: Simulate expired tokens, verify auto-refresh
2. **Boost Switch Availability**: Test with/without Smart Charge enabled
3. **Service Calls**: Validate all active services, response modes, and parameter boundaries
4. **Multi-Account Support**: Test with multiple Octopus accounts
5. **Error Resilience**: Network issues, API errors, malformed responses

##### Debug Settings
```yaml
logger:
  logs:
    custom_components.octopus_germany: debug
    custom_components.octopus_germany.octopus_germany: debug
    custom_components.octopus_germany.switch: debug
```

#### Performance Considerations

- **Base polling**: 30 minutes by default; configurable from 1 to 60 minutes.
- **Intelligent polling**: 3 minutes by default when the account supports it; configurable from 1 to 60 minutes.
- **API Call Throttling**: Prevents excessive requests
- **Cached Data Fallback**: Returns last known data on API failures
- **GraphQL complexity**: The OEG account query is kept below the backend limit; agreement standing-charge fields are loaded through a separate lightweight query.

#### Security Notes

- **Authentication Tokens**: Shared Kraken/OE API tokens are held by the runtime token manager.
- **Export Download Tokens**: File-scoped bearer tokens are stored in Home Assistant private storage. Their lifetime defaults to 24 hours and is configurable from 1 to 168 hours in integration options; changing it affects only newly issued links. Home Assistant's HTTP auth middleware does not accept the integration's custom `?token=` parameter, so the download view uses `requires_auth = False` and checks the token in constant time, its expiry, and the filename/path before serving the named export. Treat the URL as a credential and share it only with trusted recipients.
- **Credential Handling**: Email/password from config entry, not logged
- **GraphQL Endpoint**: Uses official Octopus Energy Kraken API
- **HTTPS Only**: All API communication over TLS

#### Migration & Compatibility

- **Breaking Changes**: Document in release notes
- **Config Migration**: Handle old config entries gracefully
- **API Versioning**: Monitor for Octopus API changes
- **Backward Compatibility**: Maintain for at least 2 major versions

#### Maintenance Checklist

1. **Regular Updates**:
   - Monitor Octopus API changes
   - Update GraphQL schema if needed
   - Test with Home Assistant core updates

2. **Code Quality**:
   - Follow Home Assistant coding standards
   - Maintain test coverage
   - Document all public APIs

3. **User Support**:
   - Clear error messages
   - Comprehensive documentation
   - Migration guides for breaking changes

## Known Issues & Workarounds

1. **Device Type Mapping**: Some devices may have unexpected `deviceType` values
2. **Time Zone Handling**: API uses UTC, local conversion needed for UI
3. **GraphQL Schema Evolution**: Monitor both endpoint schemas for field additions/deprecations; do not merge their distinct Query roots

## Future Considerations

- **WebSocket Support**: Real-time updates from Octopus API
- **Advanced Scheduling**: More complex charge scheduling options
- **Energy Dashboard**: Integration with HA Energy features
- **Automation Templates**: Pre-built automations for common scenarios
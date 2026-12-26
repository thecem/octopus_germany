"""Read-only device capability queries for the opt-in diagnostic."""

KRAKEN_DEVICE_PROBE_QUERY = """
query DeviceCapabilityProbe($accountNumber: String!) {
  devices(accountNumber: $accountNumber) {
    __typename
    deviceType
    ... on SmartFlexInverter {
      telemetry {
        inverter { connectionStatus powerInKw }
        battery { connectionStatus powerInKw stateOfCharge }
        solar { powerInKw }
        grid { powerInKw }
        site { consumptionInKw exportInKw }
      }
    }
  }
}
"""

BACKEND_DEVICE_PROBE_QUERY = """
query DeviceCapabilityProbe($accountNumber: String!) {
  octopusDevices(accountNumber: $accountNumber) {
    __typename
    ... on HeatPumpControllerDevice {
      status {
        sensors { telemetry { temperatureInCelsius humidityPercentage } }
        zones { telemetry { setpointInCelsius mode relaySwitchedOn heatDemand } }
      }
    }
    ... on InverterDevice {
      status { isConnected stateOfCharge chargingState }
    }
  }
}
"""

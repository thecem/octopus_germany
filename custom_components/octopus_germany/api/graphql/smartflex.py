"""GraphQL documents for SmartFlex data."""

INTELLIGENT_DATA_QUERY = """
query IntelligentDataQuery($accountNumber: String!) {
  completedDispatches(accountNumber: $accountNumber) {
    delta
    deltaKwh
    end
    endDt
    meta { location source }
    start
    startDt
  }
  devices(accountNumber: $accountNumber) {
    id
    name
    deviceType
    provider
    integrationDeviceId
    status {
      current
      currentState
      isSuspended
      ... on SmartFlexVehicleStatus {
        activePower { value timestamp }
        stateOfCharge { value timestamp }
        stateOfChargeLimit {
          upperSocLimit
          timestamp
          isLimitViolated
        }
      }
      ... on SmartFlexChargePointStatus {
        stateOfCharge { value timestamp }
        stateOfChargeLimit {
          upperSocLimit
          timestamp
          isLimitViolated
        }
      }
    }
    preferences {
      schedules { dayOfWeek max min time }
    }
    preferenceSetting {
      deviceType
      id
      mode
      unit
      scheduleSettings {
        id
        max
        min
        step
        timeFrom
        timeStep
        timeTo
      }
    }
    alerts { message publishedAt }
    ... on SmartFlexVehicle {
      preferences { mode targetType unit gridExport }
      vehicleVariant { model batterySize }
      chargingSessions(first: 100) {
        edges {
          node {
            start
            end
            stateOfChargeChange
            stateOfChargeFinal
            energyAdded { value unit }
            cost { amount currency }
            ... on SmartFlexChargingSession { type }
          }
        }
        pageInfo { hasNextPage endCursor }
      }
    }
    ... on SmartFlexChargePoint {
      preferences { mode targetType unit gridExport }
      chargingSessions(first: 100) {
        edges {
          node {
            start
            end
            stateOfChargeChange
            stateOfChargeFinal
            energyAdded { value unit }
            cost { amount currency }
            ... on SmartFlexChargingSession { type }
          }
        }
        pageInfo { hasNextPage endCursor }
      }
    }
  }
}
"""

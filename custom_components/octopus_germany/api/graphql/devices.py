"""GraphQL documents for devices."""

VEHICLE_DETAILS_QUERY = """
query Vehicle($accountNumber: String = "") {
  devices(accountNumber: $accountNumber) {
    deviceType
    id
    integrationDeviceId
    name
    preferenceSetting {
      deviceType
      id
      mode
      scheduleSettings {
        id
        max
        min
        step
        timeFrom
        timeStep
        timeTo
      }
      unit
    }
    ... on SmartFlexVehicle {
      preferences { mode targetType unit gridExport }
    }
    ... on SmartFlexChargePoint {
      preferences { targetType unit gridExport }
    }
  }
}
"""

CHARGING_SESSIONS_QUERY = """
query ChargingSessions($accountNumber: String!) {
  devices(accountNumber: $accountNumber) {
    id
    deviceType
    name
    ... on SmartFlexVehicle {
      chargingSessions(first: 100) {
        edges {
          node {
            start
            end
                        stateOfChargeChange
                        stateOfChargeFinal
            energyAdded {
              value
              unit
            }
            cost {
              amount
              currency
            }
            ... on SmartFlexChargingSession {
              type
            }
          }
        }
        pageInfo {
          hasNextPage
          endCursor
        }
      }
    }
    ... on SmartFlexChargePoint {
      chargingSessions(first: 100) {
        edges {
          node {
            start
            end
                        stateOfChargeChange
                        stateOfChargeFinal
            energyAdded {
              value
              unit
            }
            cost {
              amount
              currency
            }
            ... on SmartFlexChargingSession {
              type
            }
          }
        }
        pageInfo {
          hasNextPage
          endCursor
        }
      }
    }
  }
}
"""

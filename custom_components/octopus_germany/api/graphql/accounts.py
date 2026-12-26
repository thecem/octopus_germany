"""GraphQL documents for accounts."""

# ruff: noqa: E501

ACCOUNT_DISCOVERY_QUERY = """
query {
  viewer {
    accounts {
      number
      status
      ledgers {
        balance
        ledgerType
      }
    }
  }
}
"""

ACCOUNT_DISCOVERY_QUERY_LEGACY = """
query {
  viewer {
    accounts {
      number
      ledgers {
        balance
        ledgerType
      }
    }
  }
}
"""

ACCOUNT_CAPABILITIES_QUERY = """
query AccountCapabilities($accountNumber: String!) {
  account(accountNumber: $accountNumber) {
    allProperties {
      electricityMalos {
        agreements {
          product {
            code
            description
            fullName
            isTimeOfUse
          }
        }
        meters {
          shouldReceiveSmartMeterData
          meloNumber
        }
      }
    }
  }
  devices(accountNumber: $accountNumber) {
    id
  }
}
"""

AGREEMENT_STANDING_CHARGES_QUERY = """
query AgreementStandingCharges($accountNumber: String!) {
  account(accountNumber: $accountNumber) {
    allProperties {
      id
      electricityMalos {
        maloNumber
        agreements {
          id
          validFrom
          validTo
          product {
            code
          }
          netMonthlyStandingCharge
          standingChargeGrossRateInformation {
            date
            grossRate
            rateValidToDate
            vatRate
          }
        }
      }
    }
  }
}
"""

COMPREHENSIVE_QUERY = """
query ComprehensiveDataQuery($accountNumber: String!, $includeIntelligent: Boolean!) {
  account(accountNumber: $accountNumber) {
    id
    ledgers {
      balance
      ledgerType
    }
    allProperties {
      id
      electricityMalos {
        agreements {
          isActive
          isRevoked
          isTerminated
          product {
            code
            description
            fullName
            isTimeOfUse
          }
          unitRateGrossRateInformation {
            grossRate
          }
          unitRateInformation {
            ... on SimpleProductUnitRateInformation {
              __typename
              grossRateInformation {
                date
                grossRate
                rateValidToDate
                vatRate
              }
              latestGrossUnitRateCentsPerKwh
              netUnitRateCentsPerKwh
            }
            ... on TimeOfUseProductUnitRateInformation {
              __typename
              rates {
                grossRateInformation {
                  date
                  grossRate
                  rateValidToDate
                  vatRate
                }
                latestGrossUnitRateCentsPerKwh
                netUnitRateCentsPerKwh
                timeslotActivationRules {
                  activeFromTime
                  activeToTime
                }
                timeslotName
              }
            }
          }
          unitRateForecast {
            validFrom
            validTo
            unitRateInformation {
              __typename
              ... on SimpleProductUnitRateInformation {
                latestGrossUnitRateCentsPerKwh
              }
              ... on TimeOfUseProductUnitRateInformation {
                rates {
                  latestGrossUnitRateCentsPerKwh
                }
              }
            }
          }
          validFrom
          validTo
        }
        maloNumber
        dno {
          code
          name
        }
                meters {
          id
          meterType
          number
                    meloNumber
          hasSmartMeterGateway
          shouldReceiveSmartMeterData
          submitMeterReadingUrl
        }
        referenceConsumption
      }
      gasMalos {
        agreements {
          isActive
          isRevoked
          isTerminated
          product {
            code
            description
            fullName
            isTimeOfUse
          }
          unitRateGrossRateInformation {
            grossRate
          }
          unitRateInformation {
            ... on SimpleProductUnitRateInformation {
              __typename
              grossRateInformation {
                date
                grossRate
                rateValidToDate
                vatRate
              }
              latestGrossUnitRateCentsPerKwh
              netUnitRateCentsPerKwh
            }
            ... on TimeOfUseProductUnitRateInformation {
              __typename
              rates {
                grossRateInformation {
                  date
                  grossRate
                  rateValidToDate
                  vatRate
                }
                latestGrossUnitRateCentsPerKwh
                netUnitRateCentsPerKwh
                timeslotActivationRules {
                  activeFromTime
                  activeToTime
                }
                timeslotName
              }
            }
          }
          validFrom
          validTo
        }
        maloNumber
                meters {
          id
          meterType
          number
                    meloNumber
          shouldReceiveSmartMeterData
          submitMeterReadingUrl
        }
        referenceConsumption
      }
    }
  }
    completedDispatches(accountNumber: $accountNumber) @include(if: $includeIntelligent) {
    delta
    deltaKwh
    end
    endDt
    meta {
      location
      source
    }
    start
    startDt
  }
    devices(accountNumber: $accountNumber) @include(if: $includeIntelligent) {
    status {
      current
      currentState
      isSuspended
      ... on SmartFlexVehicleStatus {
                activePower {
                    value
                    timestamp
                }
                stateOfCharge {
                    value
                    timestamp
                }
                stateOfChargeLimit {
                    upperSocLimit
                    timestamp
                    isLimitViolated
                }
      }
      ... on SmartFlexChargePointStatus {
                stateOfCharge {
                    value
                    timestamp
                }
                stateOfChargeLimit {
                    upperSocLimit
                    timestamp
                    isLimitViolated
                }
      }
    }
    provider
    preferences {
      schedules {
        dayOfWeek
        max
        min
        time
      }
    }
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
    name
    integrationDeviceId
    id
    deviceType
    alerts {
      message
      publishedAt
    }
    ... on SmartFlexVehicle {
      id
      name
      preferences { mode targetType unit gridExport }
      status {
        current
        currentState
        isSuspended
                ... on SmartFlexVehicleStatus {
                    activePower {
                        value
                        timestamp
                    }
                    stateOfCharge {
                        value
                        timestamp
                    }
                    stateOfChargeLimit {
                        upperSocLimit
                        timestamp
                        isLimitViolated
                    }
                }
      }
      vehicleVariant { model batterySize }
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
      preferences { mode targetType unit gridExport }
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

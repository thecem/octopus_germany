"""GraphQL documents for meters."""

# ruff: noqa: E501

GAS_METER_READINGS_QUERY = """
query GasMeterReadings($accountNumber: String!, $meterId: ID!) {
  gasMeterReadings(accountNumber: $accountNumber, meterId: $meterId, first: 1) {
    edges {
      node {
        value
        readAt
        registerObisCode
        typeOfRead
        origin
        meterId
      }
    }
  }
}
"""

ELECTRICITY_METER_READINGS_QUERY = """
query ElectricityMeterReadings($accountNumber: String!, $meterId: ID!) {
  electricityMeterReadings(accountNumber: $accountNumber, meterId: $meterId, first: 1) {
    edges {
      node {
        value
        readAt
        registerObisCode
        typeOfRead
        origin
        meterId
        registerType
      }
    }
  }
}
"""

ELECTRICITY_METER_REGISTER_READINGS_QUERY = """
query ElectricityMeterRegisterReadings(
  $accountNumber: String!
  $meterId: ID!
  $first: Int!
  $after: String
) {
  electricityMeterReadings(
    accountNumber: $accountNumber
    meterId: $meterId
    first: $first
    after: $after
  ) {
    pageInfo { hasNextPage endCursor }
    edges {
      node {
        value
        readAt
        registerObisCode
        typeOfRead
        origin
        meterId
        registerType
      }
    }
  }
}
"""

ELECTRICITY_METERS_QUERY = """
query ElectricityMeters(
  $accountNumber: String!
  $meloNumber: String!
  $first: Int!
  $after: String
) {
  electricityMeters(
    accountNumber: $accountNumber
    meloNumber: $meloNumber
    first: $first
    after: $after
  ) {
    pageInfo { hasNextPage endCursor }
    edges {
      node {
        id
        number
        activeFrom
        activeTo
        meteringDirection
        readingTransmissionType
        tariffCount
        meloNumber
        hasSmartMeterGateway
        conversionFactor
      }
    }
  }
}
"""

ALTERNATIVE_METER_READINGS_QUERY_1 = """
query getMeterReadings($accountNumber: String!, $propertyId: ID!) {
  account(accountNumber: $accountNumber) {
    property(id: $propertyId) {
      electricityMeterPoints {
        id
        mpan
        meterReadings(first: 24) {
          edges {
            node {
              readAt
              value
              unit
              readingSource
            }
          }
        }
        meters {
          id
          serialNumber
          smartMeter
        }
      }
    }
  }
}
"""

ALTERNATIVE_METER_READINGS_QUERY_2 = """
query getPropertyMeasurements($accountNumber: String!, $propertyId: ID!) {
  account(accountNumber: $accountNumber) {
    property(id: $propertyId) {
      id
      address {
        line1
        postcode
      }
      electricityMeterPoints {
        id
        mpan
        meters {
          id
          serialNumber
          smartMeter
          measurements(first: 24) {
            edges {
              node {
                ... on IntervalMeasurementType {
                  startAt
                  endAt
                  value
                  unit
                }
              }
            }
          }
        }
      }
    }
  }
}
"""

ELECTRICITY_SMART_METER_READINGS_QUERY_V2 = """
query getSmartMeterUsageV2($accountNumber: String!, $propertyId: ID!, $date: Date!) {
  account(accountNumber: $accountNumber) {
    property(id: $propertyId) {
      electricityMalos {
                meters {
          id
          number
          meterType
                    meloNumber
          shouldReceiveSmartMeterData
        }
        agreements {
          product {
            code
          }
        }
      }
      measurements(
        utilityFilters: {electricityFilters: {readingFrequencyType: HOUR_INTERVAL, readingQuality: COMBINED}}
        startOn: $date
        first: 24
      ) {
        edges {
          node {
            ... on IntervalMeasurementType {
              endAt
              startAt
              unit
              value
            }
          }
        }
      }
    }
  }
}
"""

ELECTRICITY_MALO_READINGS_QUERY = """
query getElectricityMaloReadings($accountNumber: String!, $propertyId: ID!) {
  account(accountNumber: $accountNumber) {
    property(id: $propertyId) {
      electricityMalos {
                meters {
          id
          number
          meterType
                    meloNumber
          shouldReceiveSmartMeterData
          registers {
            obisCode
            registerType
            readings(first: 24) {
              edges {
                node {
                  value
                  readAt
                  typeOfRead
                  origin
                }
              }
            }
          }
        }
      }
    }
  }
}
"""

ELECTRICITY_SMART_METER_READINGS_QUERY = """
query getSmartMeterUsage($accountNumber: String!, $propertyId: ID!, $date: Date!) {
  account(accountNumber: $accountNumber) {
    property(id: $propertyId) {
      measurements(
        utilityFilters: {electricityFilters: {readingFrequencyType: HOUR_INTERVAL, readingQuality: COMBINED}}
        startOn: $date
        first: 24
      ) {
        edges {
          node {
            ... on IntervalMeasurementType {
              endAt
              startAt
              unit
              value
            }
          }
        }
      }
    }
  }
}
"""

ELECTRICITY_15MIN_READINGS_QUERY = """
query getSmartMeter15Min($accountNumber: String!, $propertyId: ID!, $date: Date!) {
  account(accountNumber: $accountNumber) {
    property(id: $propertyId) {
      measurements(
        utilityFilters: {electricityFilters: {readingFrequencyType: RAW_INTERVAL, readingQuality: COMBINED}}
        startOn: $date
        first: 96
      ) {
        edges {
          node {
            ... on IntervalMeasurementType {
              endAt
              startAt
              unit
              value
            }
          }
        }
      }
    }
  }
}
"""

ELECTRICITY_MEASUREMENTS_RANGE_QUERY = """
query getAccountMeasurements(
  $propertyId: ID!
  $first: Int!
  $after: String
  $utilityFilters: [UtilityFiltersInput!]!
  $startAt: DateTime!
  $endAt: DateTime!
  $timezone: String!
) {
  property(id: $propertyId) {
    measurements(
      first: $first
      after: $after
      utilityFilters: $utilityFilters
      startAt: $startAt
      endAt: $endAt
      timezone: $timezone
    ) {
      pageInfo {
        hasNextPage
        endCursor
      }
      edges {
        node {
          __typename
          source
          value
          unit
          ... on IntervalMeasurementType {
            startAt
            endAt
            durationInSeconds
          }
          metaData {
            utilityFilters {
              __typename
              ... on ElectricityFiltersOutput {
                marketSupplyPointId
                deviceId
                registerId
                readingDirection
                readingFrequencyType
                readingQuality
              }
            }
          }
        }
      }
    }
  }
}
"""

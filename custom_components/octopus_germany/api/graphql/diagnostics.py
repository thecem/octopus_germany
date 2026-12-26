"""GraphQL documents for diagnostics."""

INTROSPECTION_QUERY = """
query IntrospectionQuery {
  __schema {
    types {
      name
      kind
      description
      fields {
        name
        description
        type {
          name
          kind
          ofType {
            name
            kind
          }
        }
      }
    }
  }
}
"""

PROPERTY_SCHEMA_QUERY = """
query PropertySchema($accountNumber: String!, $propertyId: ID!) {
  account(accountNumber: $accountNumber) {
    property(id: $propertyId) {
      __typename
      id
            address
            electricityMalos {
                maloNumber
                meters {
                    id
                    number
                    meterType
                    meloNumber
                    shouldReceiveSmartMeterData
                }
            }
            gasMalos {
                maloNumber
                meters {
                    id
                    number
                    meterType
                    meloNumber
                    shouldReceiveSmartMeterData
                }
            }
    }
  }
}
"""

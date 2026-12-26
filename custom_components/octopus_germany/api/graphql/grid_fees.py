"""GraphQL documents for grid fees."""

VARIABLE_GRID_FEES_QUERY = """
query VariableGridFees(
  $accountNumber: String!
  $gridOperatorCode: String!
  $date: Date
) {
  variableGridFees(
    accountNumber: $accountNumber
    gridOperatorCode: $gridOperatorCode
    date: $date
  ) {
    module
    gridFees {
      gridFeeKwhRateType
      rateTypeIntervalStart
      rateTypeIntervalEnd
      validFrom
      validTo
      gridOperatorCode
      gridFeeInCentsPerKwh
    }
  }
}
"""

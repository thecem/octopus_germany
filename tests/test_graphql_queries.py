"""Compatibility tests for the GraphQL query modules."""

# ruff: noqa: INP001

from custom_components.octopus_germany.api import queries
from custom_components.octopus_germany.api.graphql import (
    accounts,
    devices,
    diagnostics,
    grid_fees,
    meters,
    smartflex,
)


def test_query_imports_remain_available_at_the_original_path() -> None:
    """Existing consumers can still import every query from api.queries."""
    for module in (accounts, devices, diagnostics, grid_fees, meters, smartflex):
        for name, value in vars(module).items():
            if name.endswith(("_QUERY", "_QUERY_1", "_QUERY_2", "_QUERY_V2")):
                assert getattr(queries, name) is value

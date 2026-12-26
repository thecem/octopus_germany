"""Compatibility imports for gas sensors."""

from custom_components.octopus_germany.gas.sensors import (
    OctopusGasBalanceSensor,
    OctopusGasContractEndSensor,
    OctopusGasContractExpiryDaysSensor,
    OctopusGasContractStartSensor,
    OctopusGasLatestReadingSensor,
    OctopusGasMaloSensor,
    OctopusGasMeloSensor,
    OctopusGasMeterSensor,
    OctopusGasPriceSensor,
    OctopusGasSmartReadingSensor,
    OctopusGasTariffSensor,
)

__all__ = [
    "OctopusGasBalanceSensor",
    "OctopusGasContractEndSensor",
    "OctopusGasContractExpiryDaysSensor",
    "OctopusGasContractStartSensor",
    "OctopusGasLatestReadingSensor",
    "OctopusGasMaloSensor",
    "OctopusGasMeloSensor",
    "OctopusGasMeterSensor",
    "OctopusGasPriceSensor",
    "OctopusGasSmartReadingSensor",
    "OctopusGasTariffSensor",
]

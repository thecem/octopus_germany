"""Compatibility imports for SmartFlex device sensors."""

from custom_components.octopus_germany.smartflex.devices import (
    OctopusDeviceStatusSensor,
    OctopusVehicleActivePowerSensor,
    OctopusVehicleBatterySizeSensor,
    OctopusVehicleDataSensor,
    OctopusVehicleLastSessionSocSensor,
)

__all__ = [
    "OctopusDeviceStatusSensor",
    "OctopusVehicleActivePowerSensor",
    "OctopusVehicleBatterySizeSensor",
    "OctopusVehicleDataSensor",
    "OctopusVehicleLastSessionSocSensor",
]

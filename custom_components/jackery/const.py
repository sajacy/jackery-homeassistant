"""Constants for the Jackery integration."""

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntityDescription,
)
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfMass,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
)

# The domain of your integration. Should be unique.
DOMAIN = "jackery"

# Polling interval
POLLING_INTERVAL_SEC = 60
STS_SLOW_STATS_INTERVAL_SEC = 900  # 15 min for cutoff & per-circuit daily totals

# Smart Transfer Switch (STS) identifiers
STS_MODEL_NAME = "HTO785A"
STS_MODEL_CODE = 2001

# STS enum mappings
WORKING_MODE_MAP: dict[int, str] = {
    0: "off",
    1: "self_powered",
    2: "auto_charge",
}
WORKING_MODE_REVERSE_MAP: dict[str, int] = {
    name: code for code, name in WORKING_MODE_MAP.items()
}
POWER_SOURCE_MAP: dict[int, str] = {
    0: "grid",
    1: "battery",
}

# STS MQTT defaults (override via GET /v1/app/config/global per region)
DEFAULT_MQTT_HOST = "us-emqx.jackeryapp.com"
DEFAULT_MQTT_PORT = 8883


def is_sts_device(device_info: dict) -> bool:
    """Return True if the device is a Jackery Smart Transfer Switch."""
    return (
        device_info.get("devModel") == STS_MODEL_NAME
        or device_info.get("modelCode") == STS_MODEL_CODE
    )


def _format_duration_tenths(value: int | float) -> float | None:
    """Convert tenths-of-an-hour duration to hours, ignoring the 999 sentinel."""
    if value == 999:
        return None
    return value / 10.0


@dataclass
class JackerySensorEntityDescription(SensorEntityDescription):
    """Describes a Jackery sensor entity."""

    value: Callable[[any], any] | None = None


# Sensor descriptions
# This defines all the sensors we'll create for each device.
SENSOR_DESCRIPTIONS: tuple[JackerySensorEntityDescription, ...] = (
    JackerySensorEntityDescription(
        key="rb",
        name="Remaining Battery",
        native_unit_of_measurement=PERCENTAGE,
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    JackerySensorEntityDescription(
        key="bt",
        name="Battery Temperature",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda value: value / 10.0,
    ),
    JackerySensorEntityDescription(
        key="op",
        name="Output Power",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    JackerySensorEntityDescription(
        key="ip",
        name="Input Power",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    JackerySensorEntityDescription(
        key="acip",
        name="AC Input Power",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    JackerySensorEntityDescription(
        key="it",
        name="Time to Full",
        native_unit_of_measurement=UnitOfTime.HOURS,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda value: value / 10.0,
    ),
    JackerySensorEntityDescription(
        key="ot",
        name="Remaining Output Time",
        native_unit_of_measurement=UnitOfTime.HOURS,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda value: value / 10.0,
    ),
    JackerySensorEntityDescription(
        key="acov",
        name="AC Output Voltage",
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda value: value / 10.0,
    ),
    JackerySensorEntityDescription(
        key="last_updated",
        name="Last Updated",
        device_class=SensorDeviceClass.TIMESTAMP,
        icon="mdi:clock",
    ),
)

# Binary sensor descriptions
# These define all binary (ON/OFF) sensors for each device.
# Note: Different device models may emit different parameters:
# - odc: DC Output (for models with single DC toggle for USB + Car)
# - odcc: DC Car Output (for models with separate DC Car toggle)
# - odcu: USB Output (for models with separate USB toggle)
BINARY_SENSOR_DESCRIPTIONS: tuple[BinarySensorEntityDescription, ...] = (
    BinarySensorEntityDescription(
        key="oac",
        name="AC Output",
        device_class=BinarySensorDeviceClass.POWER,
        icon="mdi:power-plug",
    ),
    BinarySensorEntityDescription(
        key="odc",
        name="DC Output",
        device_class=BinarySensorDeviceClass.POWER,
        icon="mdi:power",
    ),
    BinarySensorEntityDescription(
        key="odcc",
        name="DC Car Output",
        device_class=BinarySensorDeviceClass.POWER,
        icon="mdi:car",
    ),
    BinarySensorEntityDescription(
        key="odcu",
        name="USB Output",
        device_class=BinarySensorDeviceClass.POWER,
        icon="mdi:usb-port",
    ),
)


def _sts_ac_unit_sensors(prefix: str, label: str) -> tuple[JackerySensorEntityDescription, ...]:
    """Build sensor descriptions for a linked Explorer unit (ac1/ac2) on the STS."""
    return (
        JackerySensorEntityDescription(
            key=f"{prefix}_rb",
            name=f"{label} Battery",
            native_unit_of_measurement=PERCENTAGE,
            device_class=SensorDeviceClass.BATTERY,
            state_class=SensorStateClass.MEASUREMENT,
        ),
        JackerySensorEntityDescription(
            key=f"{prefix}_trb",
            name=f"{label} Total Battery",
            native_unit_of_measurement=PERCENTAGE,
            device_class=SensorDeviceClass.BATTERY,
            state_class=SensorStateClass.MEASUREMENT,
        ),
        JackerySensorEntityDescription(
            key=f"{prefix}_op",
            name=f"{label} Output Power",
            native_unit_of_measurement=UnitOfPower.WATT,
            device_class=SensorDeviceClass.POWER,
            state_class=SensorStateClass.MEASUREMENT,
        ),
        JackerySensorEntityDescription(
            key=f"{prefix}_ip",
            name=f"{label} Input Power",
            native_unit_of_measurement=UnitOfPower.WATT,
            device_class=SensorDeviceClass.POWER,
            state_class=SensorStateClass.MEASUREMENT,
        ),
        JackerySensorEntityDescription(
            key=f"{prefix}_ot",
            name=f"{label} Remaining Output Time",
            native_unit_of_measurement=UnitOfTime.HOURS,
            device_class=SensorDeviceClass.DURATION,
            state_class=SensorStateClass.MEASUREMENT,
            value=_format_duration_tenths,
        ),
        JackerySensorEntityDescription(
            key=f"{prefix}_it",
            name=f"{label} Time to Full",
            native_unit_of_measurement=UnitOfTime.HOURS,
            device_class=SensorDeviceClass.DURATION,
            state_class=SensorStateClass.MEASUREMENT,
            value=_format_duration_tenths,
        ),
    )


STS_SENSOR_DESCRIPTIONS: tuple[JackerySensorEntityDescription, ...] = (
    # Cumulative energy totals (Wh) from /v1/device/property
    JackerySensorEntityDescription(
        key="ds",
        name="Total Solar Generation",
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:solar-power",
    ),
    JackerySensorEntityDescription(
        key="dh",
        name="Total Home Consumption",
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:home-lightning-bolt",
    ),
    JackerySensorEntityDescription(
        key="dg",
        name="Total Grid Consumption",
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:transmission-tower",
    ),
    JackerySensorEntityDescription(
        key="de",
        name="Total Discharging",
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:battery-arrow-down",
    ),
    # Daily energy totals (Wh) from /v1/device/stat/today
    JackerySensorEntityDescription(
        key="today_ds",
        name="Solar Generation Today",
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:solar-power",
    ),
    JackerySensorEntityDescription(
        key="today_dh",
        name="Home Consumption Today",
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:home-lightning-bolt",
    ),
    JackerySensorEntityDescription(
        key="today_dg",
        name="Grid Consumption Today",
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:transmission-tower",
    ),
    JackerySensorEntityDescription(
        key="today_de",
        name="Discharging Today",
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:battery-arrow-down",
    ),
    # Carbon reduction stats from /v1/device/stat/carbon
    JackerySensorEntityDescription(
        key="carbon_scs",
        name="Carbon Solar Generation",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:solar-power",
    ),
    JackerySensorEntityDescription(
        key="carbon_co2",
        name="CO2 Reduction",
        native_unit_of_measurement=UnitOfMass.KILOGRAMS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:molecule-co2",
    ),
    JackerySensorEntityDescription(
        key="carbon_coal",
        name="Coal Saved",
        native_unit_of_measurement=UnitOfMass.KILOGRAMS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:fire",
    ),
    JackerySensorEntityDescription(
        key="carbon_tree",
        name="Trees Equivalent",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:tree",
    ),
    # Mode & threshold settings
    JackerySensorEntityDescription(
        key="dt",
        name="Reserve Energy",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:battery-lock",
    ),
    JackerySensorEntityDescription(
        key="en",
        name="Working Mode",
        icon="mdi:tune",
        value=lambda value: WORKING_MODE_MAP.get(value, str(value)),
    ),
    JackerySensorEntityDescription(
        key="pss",
        name="Power Source",
        icon="mdi:electric-switch",
        value=lambda value: POWER_SOURCE_MAP.get(value, str(value)),
    ),
    # Linked Explorer units (ac1 / ac2)
    *_sts_ac_unit_sensors("ac1", "AC1"),
    *_sts_ac_unit_sensors("ac2", "AC2"),
)

STS_BINARY_SENSOR_DESCRIPTIONS: tuple[BinarySensorEntityDescription, ...] = (
    BinarySensorEntityDescription(
        key="rc",
        name="Charge Now",
        icon="mdi:battery-charging-high",
    ),
    BinarySensorEntityDescription(
        key="ups",
        name="UPS Mode",
        icon="mdi:battery-sync",
    ),
    BinarySensorEntityDescription(
        key="fz_fault",
        name="Fault",
        device_class=BinarySensorDeviceClass.PROBLEM,
    ),
)

STS_PHASE2_SENSOR_DESCRIPTIONS: tuple[JackerySensorEntityDescription, ...] = (
    JackerySensorEntityDescription(
        key="cutoff_cnt",
        name="Grid Outages Today",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:transmission-tower-off",
    ),
    JackerySensorEntityDescription(
        key="cutoff_total_s",
        name="Grid Outage Duration Today",
        native_unit_of_measurement=UnitOfTime.SECONDS,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:timer-outline",
    ),
    JackerySensorEntityDescription(
        key="ac1_bp_count",
        name="AC1 Expansion Packs",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:battery-plus",
    ),
    JackerySensorEntityDescription(
        key="ac2_bp_count",
        name="AC2 Expansion Packs",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:battery-plus",
    ),
    *(
        JackerySensorEntityDescription(
            key=f"ls{idx}_today_kwh",
            name=f"Circuit {idx} Energy Today",
            native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
            device_class=SensorDeviceClass.ENERGY,
            state_class=SensorStateClass.TOTAL_INCREASING,
            icon="mdi:lightning-bolt",
        )
        for idx in range(1, 13)
    ),
)

"""Unit tests for Jackery Smart Transfer Switch (HTO785A) support."""

from __future__ import annotations

import importlib
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _install_ha_stubs() -> None:
    """Install minimal Home Assistant & crypto stubs so modules import standalone."""
    if "homeassistant" in sys.modules:
        return

    def _mod(name: str, **attrs) -> types.ModuleType:
        m = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(m, k, v)
        sys.modules[name] = m
        return m

    from dataclasses import dataclass

    @dataclass
    class _DummyDesc:
        key: str = ""
        name: str | None = None
        native_unit_of_measurement: str | None = None
        device_class: str | None = None
        state_class: str | None = None
        icon: str | None = None

    _mod("homeassistant")
    _mod("homeassistant.config_entries", ConfigEntry=object)
    _mod("homeassistant.core", HomeAssistant=object)
    _mod(
        "homeassistant.const",
        CONF_PASSWORD="password",
        CONF_USERNAME="username",
        PERCENTAGE="%",
        Platform=types.SimpleNamespace(
            SENSOR="sensor",
            BINARY_SENSOR="binary_sensor",
            SWITCH="switch",
            NUMBER="number",
            SELECT="select",
        ),
        UnitOfElectricPotential=types.SimpleNamespace(VOLT="V"),
        UnitOfEnergy=types.SimpleNamespace(WATT_HOUR="Wh", KILO_WATT_HOUR="kWh"),
        UnitOfMass=types.SimpleNamespace(KILOGRAMS="kg"),
        UnitOfPower=types.SimpleNamespace(WATT="W"),
        UnitOfTemperature=types.SimpleNamespace(CELSIUS="°C"),
        UnitOfTime=types.SimpleNamespace(HOURS="h", SECONDS="s"),
    )
    _mod("homeassistant.components")
    _mod(
        "homeassistant.components.sensor",
        SensorDeviceClass=types.SimpleNamespace(
            BATTERY="battery",
            DURATION="duration",
            ENERGY="energy",
            POWER="power",
            TEMPERATURE="temperature",
            TIMESTAMP="timestamp",
            VOLTAGE="voltage",
        ),
        SensorEntityDescription=_DummyDesc,
        SensorStateClass=types.SimpleNamespace(
            MEASUREMENT="measurement",
            TOTAL_INCREASING="total_increasing",
        ),
    )
    _mod(
        "homeassistant.components.binary_sensor",
        BinarySensorDeviceClass=types.SimpleNamespace(
            POWER="power",
            PROBLEM="problem",
        ),
        BinarySensorEntityDescription=_DummyDesc,
    )
    _mod("homeassistant.helpers")
    _mod(
        "homeassistant.helpers.update_coordinator",
        DataUpdateCoordinator=object,
        UpdateFailed=Exception,
    )
    _mod("homeassistant.util", dt=types.SimpleNamespace(now=lambda: "now"))
    _mod("async_timeout", timeout=MagicMock())
    _mod("requests", RequestException=Exception, get=MagicMock(), post=MagicMock())
    _mod("Cryptodome")
    _mod("Cryptodome.Cipher", AES=MagicMock(), PKCS1_v1_5=MagicMock())
    _mod("Cryptodome.PublicKey", RSA=MagicMock())
    _mod("Cryptodome.Util")
    _mod("Cryptodome.Util.Padding", pad=lambda x, y: x)


_install_ha_stubs()

const = importlib.import_module("custom_components.jackery.const")
api_mod = importlib.import_module("custom_components.jackery.api")
init_mod = importlib.import_module("custom_components.jackery.__init__")


class TestSTSSupport(unittest.TestCase):
    """Verify STS detection, flattening, transforms, and API helpers."""

    def test_is_sts_device(self) -> None:
        self.assertTrue(const.is_sts_device({"devModel": "HTO785A"}))
        self.assertTrue(const.is_sts_device({"modelCode": 2001}))
        self.assertFalse(const.is_sts_device({"devModel": "HTE1195000A", "modelCode": 13}))
        self.assertFalse(const.is_sts_device({}))

    def test_duration_sentinel(self) -> None:
        self.assertEqual(const._format_duration_tenths(43), 4.3)
        self.assertEqual(const._format_duration_tenths(169), 16.9)
        self.assertIsNone(const._format_duration_tenths(999))

    def test_flatten_sts_properties(self) -> None:
        props = {
            "op": 514,
            "rb": 52,
            "fz": {"rtc": 0, "bs1": 0, "ol": 0},
            "ac1": {"rb": 63, "trb": 61, "op": 245, "ip": 0, "ot": 169, "it": 999, "bp": [{"sn": "x", "rb": 64}]},
            "ac2": {"rb": 31, "trb": 31, "op": 269, "ip": 0, "ot": 43, "it": 999, "bp": []},
        }
        today = {"ds": 113, "dh": 8669, "dg": 11528, "de": 4856}
        carbon = {"scs": 447.947, "co2": 446.6, "tree": 0.3, "coal": 161.26}

        init_mod.flatten_sts_properties(props, today_stats=today, carbon_stats=carbon)

        self.assertEqual(props["ac1_rb"], 63)
        self.assertEqual(props["ac1_trb"], 61)
        self.assertEqual(props["ac2_op"], 269)
        self.assertNotIn("ac1_bp", props)
        self.assertEqual(props["fz_fault"], 0)
        self.assertEqual(props["today_ds"], 113)
        self.assertEqual(props["today_dh"], 8669)
        self.assertEqual(props["carbon_co2"], 446.6)

        props_fault = {"fz": {"rtc": 0, "ol": 1}}
        init_mod.flatten_sts_properties(props_fault)
        self.assertEqual(props_fault["fz_fault"], 1)

    def test_mode_and_source_transforms(self) -> None:
        descs = {d.key: d for d in const.STS_SENSOR_DESCRIPTIONS}
        self.assertEqual(descs["en"].value(0), "off")
        self.assertEqual(descs["en"].value(1), "self_powered")
        self.assertEqual(descs["en"].value(2), "auto_charge")
        self.assertEqual(descs["en"].value(9), "9")
        self.assertEqual(descs["pss"].value(0), "grid")
        self.assertEqual(descs["pss"].value(1), "battery")

    def test_api_stat_methods(self) -> None:
        client = api_mod.JackeryAPI("user@example.com", "pw")
        with patch.object(client, "_get_request", return_value={"code": 0, "data": {}}) as mock_get:
            client.get_device_stat_today("SN123")
            mock_get.assert_called_with("/v1/device/stat/today", params={"deviceSn": "SN123"})

            client.get_device_stat_carbon("SN123")
            mock_get.assert_called_with("/v1/device/stat/carbon", params={"deviceSn": "SN123"})

            client.get_device_stat("SN123", "ls4", "2026-12-19", "2026-12-19", "day")
            mock_get.assert_called_with(
                "/v1/device/stat",
                params={
                    "beginDate": "2026-12-19",
                    "dateType": "day",
                    "deviceSn": "SN123",
                    "endDate": "2026-12-19",
                    "key": "ls4",
                },
            )


if __name__ == "__main__":
    unittest.main()

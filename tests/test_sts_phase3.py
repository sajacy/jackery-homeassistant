"""Unit tests for Phase 3 STS MQTT protocol helpers and client."""

from __future__ import annotations

import base64
import importlib
import unittest

from tests import test_sts  # installs HA stubs

const = test_sts.const
mqtt_mod = importlib.import_module("custom_components.jackery.mqtt_client")


class TestSTSPhase3(unittest.TestCase):
    """Verify MQTT envelopes, Base64 decoding, delta merging, and commands."""

    def test_decode_circuit_name(self) -> None:
        enc = base64.b64encode(b"Heat Pump").decode("ascii")
        self.assertEqual(mqtt_mod.decode_circuit_name(enc, "Circuit 2"), "Heat Pump")
        self.assertEqual(mqtt_mod.decode_circuit_name("", "Circuit 1"), "Circuit 1")
        self.assertEqual(mqtt_mod.decode_circuit_name(None, "Circuit 5"), "Circuit 5")

    def test_build_command_envelope(self) -> None:
        payload = mqtt_mod.build_command(
            "SN123",
            mqtt_mod.CMD_SET_CIRCUIT,
            "DevicePropertyChange",
            {"idx": 4, "sw": 1},
            now_ms=1700000000123,
        )
        self.assertEqual(payload["id"], 1700000000)
        self.assertEqual(payload["timestamp"], 1700000000123)
        self.assertEqual(payload["deviceSn"], "SN123")
        self.assertEqual(payload["actionId"], 12)
        self.assertEqual(payload["body"], {"cmd": 12, "code": 0, "idx": 4, "sw": 1})

    def test_merge_circuit_deltas_and_handle_payload(self) -> None:
        updates: list[dict] = []
        client = mqtt_mod.JackeryMQTTClient(
            user_id="U1",
            token="T1",
            device_sn="SN123",
            on_update=updates.append,
        )
        self.assertEqual(client.command_topic, "hb/app/U1/command")
        self.assertIn("hb/app/U1/device", client.subscribe_topics)

        # Full circuit query response
        nm = base64.b64encode(b"Office").decode("ascii")
        client.handle_payload(
            {
                "deviceSn": "SN123",
                "actionId": 10,
                "body": {"cmd": 10, "cir": [{"idx": 12, "sw": 1, "pc": 88, "nm": nm, "pr": 0}]},
            }
        )
        self.assertEqual(client.circuits[12]["name"], "Office")
        self.assertEqual(client.circuits[12]["pc"], 88)

        # Partial delta updates only pc without wiping name or sw
        client.handle_payload(
            {
                "deviceSn": "SN123",
                "actionId": 1,
                "body": {"cir": [{"idx": 12, "pc": 69}], "en": 2, "dt": 42, "rc": 1},
            }
        )
        self.assertEqual(client.circuits[12]["name"], "Office")
        self.assertEqual(client.circuits[12]["sw"], 1)
        self.assertEqual(client.circuits[12]["pc"], 69)
        self.assertEqual(client.state["en"], 2)
        self.assertEqual(client.state["dt"], 42)
        self.assertEqual(client.state["rc"], 1)
        self.assertEqual(len(updates), 2)

    def test_command_builders_and_clamp(self) -> None:
        client = mqtt_mod.JackeryMQTTClient("U1", "T1", "SN123")
        self.assertEqual(client.set_charge_now(True)["body"]["rc"], 1)
        self.assertEqual(client.set_charge_now(False)["body"]["rc"], 0)
        self.assertEqual(client.set_reserve_energy(150)["body"]["dt"], 100)
        self.assertEqual(client.set_reserve_energy(-5)["body"]["dt"], 0)
        self.assertEqual(client.set_working_mode(1)["body"]["en"], 1)
        self.assertEqual(client.query_schedules()["actionId"], 15)
        self.assertEqual(client.query_current_schedule()["actionId"], 21)
        self.assertEqual(const.WORKING_MODE_REVERSE_MAP["self_powered"], 1)
        self.assertEqual(const.WORKING_MODE_REVERSE_MAP["auto_charge"], 2)


if __name__ == "__main__":
    unittest.main()

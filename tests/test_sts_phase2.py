"""Unit tests for Phase 2 STS REST stats (cutoff, expansion packs, ls1..ls12)."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from tests import test_sts  # installs HA stubs

api_mod = test_sts.api_mod
const = test_sts.const
init_mod = test_sts.init_mod


class TestSTSPhase2(unittest.TestCase):
    """Verify Phase 2 STS API helpers and flattening."""

    def test_phase2_api_helpers(self) -> None:
        client = api_mod.JackeryAPI("user@example.com", "pw")
        with patch.object(client, "_get_request", return_value={"code": 0, "data": {}}) as mock_get:
            client.get_device_stat_cutoff("SN123", "2026-12-19", "2026-12-19")
            mock_get.assert_called_with(
                "/v1/device/stat/cutoff",
                params={
                    "beginDate": "2026-12-19",
                    "deviceSn": "SN123",
                    "endDate": "2026-12-19",
                },
            )
            client.get_battery_pack_list("SN123")
            mock_get.assert_called_with(
                "/v1/device/battery/pack/list",
                params={"deviceSn": "SN123"},
            )

    def test_flatten_cutoff_bp_and_circuits(self) -> None:
        props = {
            "ac1": {"rb": 63, "bp": [{"sn": "BP1", "rb": 64}]},
            "ac2": {"rb": 31, "bp": []},
        }
        init_mod.flatten_sts_properties(
            props,
            cutoff_stats={"cnt": 2, "totalInterval": 12500},
            circuit_totals_kwh={4: 2.36, 12: 0.66},
        )
        self.assertEqual(props["ac1_bp_count"], 1)
        self.assertEqual(props["ac2_bp_count"], 0)
        self.assertEqual(props["cutoff_cnt"], 2)
        self.assertEqual(props["cutoff_total_s"], 12.5)
        self.assertEqual(props["ls4_today_kwh"], 2.36)
        self.assertEqual(props["ls12_today_kwh"], 0.66)

        props_zero: dict = {}
        init_mod.flatten_sts_properties(props_zero, cutoff_stats={"cnt": 0})
        self.assertEqual(props_zero["cutoff_cnt"], 0)
        self.assertEqual(props_zero["cutoff_total_s"], 0.0)

    def test_phase2_sensor_keys_present(self) -> None:
        keys = {d.key for d in const.STS_PHASE2_SENSOR_DESCRIPTIONS}
        for required in ("cutoff_cnt", "cutoff_total_s", "ac1_bp_count", "ac2_bp_count", "ls1_today_kwh", "ls12_today_kwh"):
            self.assertIn(required, keys)


if __name__ == "__main__":
    unittest.main()

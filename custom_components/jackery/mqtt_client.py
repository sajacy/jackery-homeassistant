"""MQTT client and protocol helpers for Jackery Smart Transfer Switch (HTO785A)."""

from __future__ import annotations

import base64
import json
import logging
import ssl
import time
import uuid
from collections.abc import Callable
from typing import Any

from .const import DEFAULT_MQTT_HOST, DEFAULT_MQTT_PORT

_LOGGER = logging.getLogger(__name__)

# Command actionId / cmd constants captured from Jackery iOS v2.5.0
CMD_SYNC_TIMEZONE = 3
CMD_CHARGE_NOW = 5
CMD_RESERVE_ENERGY = 7
CMD_QUERY_CIRCUITS = 10
CMD_SET_CIRCUIT = 12
CMD_QUERY_SCHEDULES = 15
CMD_SET_WORKING_MODE = 20
CMD_QUERY_CURRENT_SCHEDULE = 21


def decode_circuit_name(encoded: str | None, fallback: str = "") -> str:
    """Decode a Base64 UTF-8 circuit label from body.cir[].nm."""
    if not encoded:
        return fallback
    try:
        return base64.b64decode(encoded).decode("utf-8").strip() or fallback
    except Exception:
        return fallback


def build_command(
    device_sn: str,
    action_id: int,
    message_type: str,
    body_extra: dict[str, Any] | None = None,
    now_ms: int | None = None,
) -> dict[str, Any]:
    """Build a command envelope for hb/app/<userId>/command."""
    ts_ms = now_ms if now_ms is not None else int(time.time() * 1000)
    body: dict[str, Any] = {"cmd": action_id, "code": 0}
    if body_extra:
        body.update(body_extra)
    return {
        "id": ts_ms // 1000,
        "timestamp": ts_ms,
        "deviceSn": device_sn,
        "messageType": message_type,
        "actionId": action_id,
        "version": 1,
        "body": body,
    }


def merge_circuit_deltas(
    current: dict[int, dict[str, Any]], deltas: list[dict[str, Any]]
) -> dict[int, dict[str, Any]]:
    """Merge partial body.cir[] updates keyed by circuit index (1..12)."""
    for item in deltas:
        idx = item.get("idx")
        if idx is None:
            continue
        entry = current.setdefault(int(idx), {"idx": int(idx)})
        for key in ("sw", "pc", "pr", "sph"):
            if key in item:
                entry[key] = item[key]
        if "nm" in item:
            entry["nm"] = item["nm"]
            entry["name"] = decode_circuit_name(item["nm"], f"Circuit {idx}")
    return current


def decode_jwt_user_id(token: str | None) -> str | None:
    """Best-effort extract userId from a JWT payload without verifying signature."""
    if not token:
        return None
    parts = token.split(".")
    if len(parts) < 2:
        return None
    payload_b64 = parts[1] + ("=" * (-len(parts[1]) % 4))
    try:
        payload = json.loads(base64.urlsafe_b64decode(payload_b64).decode("utf-8"))
    except Exception:
        return None
    for key in ("userId", "user_id", "uid", "sub"):
        val = payload.get(key)
        if val is not None and str(val).strip():
            return str(val).strip()
    return None


class JackeryMQTTClient:
    """Thin TLS MQTT v3.1.1 client for Jackery STS control and live telemetry."""

    def __init__(
        self,
        user_id: str,
        token: str,
        device_sn: str,
        host: str = DEFAULT_MQTT_HOST,
        port: int = DEFAULT_MQTT_PORT,
        on_update: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.user_id = str(user_id)
        self.token = token
        self.device_sn = device_sn
        self.host = host
        self.port = port
        self._listeners: list[Callable[[dict[str, Any]], None]] = []
        if on_update is not None:
            self._listeners.append(on_update)
        self._client: Any = None
        self.circuits: dict[int, dict[str, Any]] = {}
        self.state: dict[str, Any] = {}

    def add_listener(self, callback: Callable[[dict[str, Any]], None]) -> Callable[[], None]:
        """Register a state-update listener and return an unsubscribe callback."""
        self._listeners.append(callback)

        def _remove() -> None:
            if callback in self._listeners:
                self._listeners.remove(callback)

        return _remove

    @property
    def command_topic(self) -> str:
        return f"hb/app/{self.user_id}/command"

    @property
    def subscribe_topics(self) -> tuple[str, ...]:
        return (
            f"hb/app/{self.user_id}/device",
            f"hb/app/{self.user_id}/notice",
            f"hb/app/{self.user_id}/alert",
        )

    def handle_payload(self, payload: dict[str, Any]) -> None:
        """Process an incoming JSON message from hb/app/<userId>/device."""
        if payload.get("deviceSn") and payload.get("deviceSn") != self.device_sn:
            return
        body = payload.get("body")
        if not isinstance(body, dict):
            return
        if isinstance(body.get("cir"), list):
            merge_circuit_deltas(self.circuits, body["cir"])
        for key in ("op", "ip", "rb", "ot", "dt", "en", "rc", "pss", "ups"):
            if key in body:
                self.state[key] = body[key]
        if self._listeners:
            snapshot = {"state": dict(self.state), "circuits": dict(self.circuits)}
            for listener in list(self._listeners):
                try:
                    listener(snapshot)
                except Exception as err:
                    _LOGGER.debug("Jackery MQTT listener error: %s", err)

    def connect(self) -> None:
        """Connect to the EMQX broker over TLS (paho-mqtt 1.x/2.x compatible)."""
        import paho.mqtt.client as mqtt

        client_id = f"{self.user_id}@APP"
        username = f"{self.user_id}@{uuid.uuid4()}"
        if hasattr(mqtt, "CallbackAPIVersion"):
            client = mqtt.Client(
                callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
                client_id=client_id,
                protocol=mqtt.MQTTv311,
            )

            def _on_connect(cli, _userdata, _flags, reason_code, _properties=None):
                if reason_code == 0:
                    for topic in self.subscribe_topics:
                        cli.subscribe(topic, qos=0)
                    self.query_circuits()
                else:
                    _LOGGER.warning("Jackery MQTT connect returned rc=%s", reason_code)

        else:
            client = mqtt.Client(client_id=client_id, protocol=mqtt.MQTTv311)

            def _on_connect(cli, _userdata, _flags, rc):
                if rc == 0:
                    for topic in self.subscribe_topics:
                        cli.subscribe(topic, qos=0)
                    self.query_circuits()
                else:
                    _LOGGER.warning("Jackery MQTT connect returned rc=%s", rc)

        client.username_pw_set(username=username, password=self.token)
        client.tls_set(cert_reqs=ssl.CERT_REQUIRED)

        def _on_message(_cli, _userdata, msg):
            try:
                data = json.loads(msg.payload.decode("utf-8"))
            except Exception:
                return
            self.handle_payload(data)

        client.on_connect = _on_connect
        client.on_message = _on_message
        client.reconnect_delay_set(min_delay=5, max_delay=120)
        client.connect(self.host, self.port, keepalive=60)
        client.loop_start()
        self._client = client

    def disconnect(self) -> None:
        if self._client is not None:
            try:
                self._client.loop_stop()
                self._client.disconnect()
            finally:
                self._client = None

    def _publish(self, payload: dict[str, Any]) -> None:
        if self._client is None:
            raise RuntimeError("MQTT client is not connected")
        self._client.publish(self.command_topic, json.dumps(payload), qos=1)

    def query_circuits(self) -> dict[str, Any]:
        payload = build_command(self.device_sn, CMD_QUERY_CIRCUITS, "QueryCircuitProperty")
        if self._client is not None:
            self._publish(payload)
        return payload

    def set_circuit(self, idx: int, on: bool) -> dict[str, Any]:
        payload = build_command(
            self.device_sn,
            CMD_SET_CIRCUIT,
            "DevicePropertyChange",
            {"idx": int(idx), "sw": 1 if on else 0},
        )
        if self._client is not None:
            self._publish(payload)
        return payload

    def set_charge_now(self, on: bool) -> dict[str, Any]:
        payload = build_command(
            self.device_sn,
            CMD_CHARGE_NOW,
            "DevicePropertyChange",
            {"rc": 1 if on else 0},
        )
        if self._client is not None:
            self._publish(payload)
        return payload

    def set_reserve_energy(self, percent: int) -> dict[str, Any]:
        clamped = max(0, min(100, int(percent)))
        payload = build_command(
            self.device_sn,
            CMD_RESERVE_ENERGY,
            "DevicePropertyChange",
            {"dt": clamped},
        )
        if self._client is not None:
            self._publish(payload)
        return payload

    def set_working_mode(self, mode_code: int) -> dict[str, Any]:
        payload = build_command(
            self.device_sn,
            CMD_SET_WORKING_MODE,
            "DevicePropertyChange",
            {"en": int(mode_code)},
        )
        if self._client is not None:
            self._publish(payload)
        return payload

    def query_schedules(self) -> dict[str, Any]:
        payload = build_command(
            self.device_sn, CMD_QUERY_SCHEDULES, "QueryElectricityStrategy"
        )
        if self._client is not None:
            self._publish(payload)
        return payload

    def query_current_schedule(self) -> dict[str, Any]:
        payload = build_command(
            self.device_sn,
            CMD_QUERY_CURRENT_SCHEDULE,
            "QueryCurrentElectricityStrategy",
        )
        if self._client is not None:
            self._publish(payload)
        return payload

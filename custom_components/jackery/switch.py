"""Switch platform for Jackery Smart Transfer Switch (circuits & Charge Now)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, is_sts_device
from .mqtt_client import JackeryMQTTClient


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up STS switch entities when an MQTT client is available."""
    entry_data = hass.data[DOMAIN][config_entry.entry_id]
    mqtt_clients: dict[str, JackeryMQTTClient] = entry_data.get("mqtt_clients", {})
    devices: list[dict] = entry_data["devices"]

    entities: list[SwitchEntity] = []
    for device in devices:
        dev_id = device["devId"]
        if is_sts_device(device) and dev_id in mqtt_clients:
            client = mqtt_clients[dev_id]
            entities.append(JackeryChargeNowSwitch(client, device))
            for idx in range(1, 13):
                entities.append(JackeryCircuitSwitch(client, device, idx))

    async_add_entities(entities)


class _JackeryMQTTEntity(SwitchEntity):
    """Base switch wired to live MQTT listener updates."""

    _client: JackeryMQTTClient
    _unsub: Any = None

    async def async_added_to_hass(self) -> None:
        self._unsub = self._client.add_listener(
            lambda _snapshot: self.hass.loop.call_soon_threadsafe(
                self.async_write_ha_state
            )
        )

    async def async_will_remove_from_hass(self) -> None:
        if self._unsub:
            self._unsub()
            self._unsub = None


class JackeryChargeNowSwitch(_JackeryMQTTEntity):
    """Switch controlling STS Charge Now (cmd: 5, rc)."""

    def __init__(self, client: JackeryMQTTClient, device_info: dict) -> None:
        self._client = client
        self._device_id = device_info["devId"]
        self._attr_unique_id = f"{self._device_id}_charge_now"
        self._attr_name = "Charge Now"
        self._attr_icon = "mdi:battery-charging-high"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, self._device_id)},
            "name": device_info.get("devName", f"Jackery Device {self._device_id}"),
            "manufacturer": "Jackery",
            "model": device_info.get("productType") or device_info.get("devModel"),
        }

    @property
    def is_on(self) -> bool | None:
        val = self._client.state.get("rc")
        return None if val is None else val == 1

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.hass.async_add_executor_job(self._client.set_charge_now, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.hass.async_add_executor_job(self._client.set_charge_now, False)


class JackeryCircuitSwitch(_JackeryMQTTEntity):
    """Switch controlling an individual STS circuit (cmd: 12, idx/sw)."""

    def __init__(
        self, client: JackeryMQTTClient, device_info: dict, idx: int
    ) -> None:
        self._client = client
        self._device_id = device_info["devId"]
        self._idx = idx
        self._attr_unique_id = f"{self._device_id}_circuit_{idx}"
        self._attr_icon = "mdi:electric-switch"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, self._device_id)},
            "name": device_info.get("devName", f"Jackery Device {self._device_id}"),
            "manufacturer": "Jackery",
            "model": device_info.get("productType") or device_info.get("devModel"),
        }

    @property
    def name(self) -> str:
        circuit = self._client.circuits.get(self._idx) or {}
        return circuit.get("name") or f"Circuit {self._idx}"

    @property
    def is_on(self) -> bool | None:
        circuit = self._client.circuits.get(self._idx)
        if not circuit or "sw" not in circuit:
            return None
        return circuit["sw"] == 1

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        circuit = self._client.circuits.get(self._idx) or {}
        return {
            "circuit_index": self._idx,
            "power_w": circuit.get("pc"),
            "priority": circuit.get("pr"),
        }

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.hass.async_add_executor_job(self._client.set_circuit, self._idx, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.hass.async_add_executor_job(
            self._client.set_circuit, self._idx, False
        )

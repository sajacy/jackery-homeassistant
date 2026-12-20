"""Select platform for Jackery Smart Transfer Switch (Working Mode)."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    DOMAIN,
    WORKING_MODE_MAP,
    WORKING_MODE_REVERSE_MAP,
    is_sts_device,
)
from .mqtt_client import JackeryMQTTClient


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up STS select entities when an MQTT client is available."""
    entry_data = hass.data[DOMAIN][config_entry.entry_id]
    mqtt_clients: dict[str, JackeryMQTTClient] = entry_data.get("mqtt_clients", {})
    devices: list[dict] = entry_data["devices"]

    entities = [
        JackeryWorkingModeSelect(mqtt_clients[d["devId"]], d)
        for d in devices
        if is_sts_device(d) and d["devId"] in mqtt_clients
    ]
    async_add_entities(entities)


class JackeryWorkingModeSelect(SelectEntity):
    """Select entity for STS Working Mode (cmd: 20, en)."""

    _attr_name = "Working Mode"
    _attr_icon = "mdi:tune"
    _attr_options = list(WORKING_MODE_REVERSE_MAP.keys())

    def __init__(self, client: JackeryMQTTClient, device_info: dict) -> None:
        self._client = client
        self._unsub = None
        self._device_id = device_info["devId"]
        self._attr_unique_id = f"{self._device_id}_working_mode"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, self._device_id)},
            "name": device_info.get("devName", f"Jackery Device {self._device_id}"),
            "manufacturer": "Jackery",
            "model": device_info.get("productType") or device_info.get("devModel"),
        }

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

    @property
    def current_option(self) -> str | None:
        val = self._client.state.get("en")
        return WORKING_MODE_MAP.get(val) if val is not None else None

    async def async_select_option(self, option: str) -> None:
        code = WORKING_MODE_REVERSE_MAP.get(option)
        if code is None:
            raise ValueError(f"Unsupported working mode: {option}")
        await self.hass.async_add_executor_job(self._client.set_working_mode, code)

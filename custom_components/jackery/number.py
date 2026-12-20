"""Number platform for Jackery Smart Transfer Switch (Reserve Energy %)."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, is_sts_device
from .mqtt_client import JackeryMQTTClient


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up STS number entities when an MQTT client is available."""
    entry_data = hass.data[DOMAIN][config_entry.entry_id]
    mqtt_clients: dict[str, JackeryMQTTClient] = entry_data.get("mqtt_clients", {})
    devices: list[dict] = entry_data["devices"]

    entities = [
        JackeryReserveEnergyNumber(mqtt_clients[d["devId"]], d)
        for d in devices
        if is_sts_device(d) and d["devId"] in mqtt_clients
    ]
    async_add_entities(entities)


class JackeryReserveEnergyNumber(NumberEntity):
    """Number entity for STS Reserve Energy / discharge threshold (cmd: 7, dt)."""

    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.SLIDER
    _attr_icon = "mdi:battery-lock"
    _attr_name = "Reserve Energy"

    def __init__(self, client: JackeryMQTTClient, device_info: dict) -> None:
        self._client = client
        self._unsub = None
        self._device_id = device_info["devId"]
        self._attr_unique_id = f"{self._device_id}_reserve_energy"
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
    def native_value(self) -> float | None:
        val = self._client.state.get("dt")
        return None if val is None else float(val)

    async def async_set_native_value(self, value: float) -> None:
        await self.hass.async_add_executor_job(
            self._client.set_reserve_energy, int(round(value))
        )

"""The Jackery integration."""

from __future__ import annotations

import logging
import time
from datetime import timedelta

import async_timeout
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)
from homeassistant.util import dt as dt_util

from .api import JackeryAPI, JackeryAuthenticationError
from .const import (
    DOMAIN,
    POLLING_INTERVAL_SEC,
    STS_SLOW_STATS_INTERVAL_SEC,
    is_sts_device,
)
from .mqtt_client import JackeryMQTTClient, decode_jwt_user_id

PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.SWITCH,
    Platform.NUMBER,
    Platform.SELECT,
]


def flatten_sts_properties(
    properties: dict,
    today_stats: dict | None = None,
    carbon_stats: dict | None = None,
    cutoff_stats: dict | None = None,
    circuit_totals_kwh: dict[int, float] | None = None,
) -> dict:
    """Enrich STS properties with flattened ac1/ac2, fault flag, and REST stats."""
    for unit_key in ("ac1", "ac2"):
        unit = properties.get(unit_key)
        if isinstance(unit, dict):
            bp_list = unit.get("bp")
            if isinstance(bp_list, list):
                properties[f"{unit_key}_bp_count"] = len(bp_list)
            for field, val in unit.items():
                if field != "bp":
                    properties[f"{unit_key}_{field}"] = val

    faults = properties.get("fz")
    if isinstance(faults, dict):
        properties["fz_fault"] = 1 if any(faults.values()) else 0

    if isinstance(today_stats, dict):
        for field in ("ds", "dh", "dg", "de"):
            if field in today_stats:
                properties[f"today_{field}"] = today_stats[field]

    if isinstance(carbon_stats, dict):
        for field in ("scs", "co2", "tree", "coal"):
            if field in carbon_stats:
                properties[f"carbon_{field}"] = carbon_stats[field]

    if isinstance(cutoff_stats, dict):
        if "cnt" in cutoff_stats:
            properties["cutoff_cnt"] = cutoff_stats["cnt"]
        if "totalInterval" in cutoff_stats and cutoff_stats["totalInterval"] is not None:
            properties["cutoff_total_s"] = round(cutoff_stats["totalInterval"] / 1000.0, 1)
        elif cutoff_stats.get("cnt") == 0:
            properties["cutoff_total_s"] = 0.0

    if isinstance(circuit_totals_kwh, dict):
        for idx, total in circuit_totals_kwh.items():
            properties[f"ls{idx}_today_kwh"] = total

    return properties

PLATFORMS: list[Platform] = [Platform.SENSOR, Platform.BINARY_SENSOR]
_LOGGER = logging.getLogger(__name__)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Set up the Jackery integration."""
    # For config flow based integrations, this function should return True
    # to allow the integration to be discovered and configured via the UI
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Jackery from a config entry."""
    hass.data.setdefault(DOMAIN, {})

    api = JackeryAPI(
        account=entry.data[CONF_USERNAME],
        password=entry.data[CONF_PASSWORD],
    )

    try:
        # Get the list of devices to set up coordinators for each one
        device_list_response = await hass.async_add_executor_job(api.get_device_list)
        devices = device_list_response.get("data", [])
        if not devices:
            _LOGGER.warning("No Jackery devices found for this account.")
            return False
    except JackeryAuthenticationError as err:
        _LOGGER.error("Authentication failed while fetching device list: %s", err)
        return False
    except Exception as err:
        _LOGGER.error("Failed to fetch device list: %s", err)
        return False

    coordinators = {}
    mqtt_clients: dict[str, JackeryMQTTClient] = {}
    for device in devices:
        device_id = device["devId"]
        device_sn = device.get("devSn")
        device_name = device.get("devName", f"Jackery Device {device_id}")
        sts_device = is_sts_device(device)
        slow_cache: dict = {
            "last_fetch": 0.0,
            "cutoff_stats": None,
            "circuit_totals_kwh": {},
        }

        async def _async_update_data(
            api_client=api,
            dev_id=device_id,
            dev_sn=device_sn,
            is_sts=sts_device,
            cache=slow_cache,
        ):
            """Fetch data from API endpoint."""
            try:
                async with async_timeout.timeout(10):
                    data = await hass.async_add_executor_job(
                        api_client.get_device_detail, dev_id
                    )
                    properties = data.get("data", {}).get("properties", {})
                    if is_sts:
                        today_stats = None
                        carbon_stats = None
                        if dev_sn:
                            try:
                                today_resp = await hass.async_add_executor_job(
                                    api_client.get_device_stat_today, dev_sn
                                )
                                today_stats = today_resp.get("data")
                            except Exception as stat_err:
                                _LOGGER.warning(
                                    "Failed to fetch STS today stats for %s: %s",
                                    dev_id,
                                    stat_err,
                                )
                            try:
                                carbon_resp = await hass.async_add_executor_job(
                                    api_client.get_device_stat_carbon, dev_sn
                                )
                                carbon_stats = carbon_resp.get("data")
                            except Exception as stat_err:
                                _LOGGER.warning(
                                    "Failed to fetch STS carbon stats for %s: %s",
                                    dev_id,
                                    stat_err,
                                )
                            now_mono = time.monotonic()
                            if (
                                now_mono - cache["last_fetch"]
                                >= STS_SLOW_STATS_INTERVAL_SEC
                                or cache["last_fetch"] == 0.0
                            ):
                                today_str = dt_util.now().strftime("%Y-%m-%d")
                                try:
                                    cutoff_resp = await hass.async_add_executor_job(
                                        api_client.get_device_stat_cutoff,
                                        dev_sn,
                                        today_str,
                                        today_str,
                                    )
                                    cache["cutoff_stats"] = cutoff_resp.get("data")
                                except Exception as stat_err:
                                    _LOGGER.warning(
                                        "Failed to fetch STS cutoff stats for %s: %s",
                                        dev_id,
                                        stat_err,
                                    )
                                totals: dict[int, float] = {}
                                for idx in range(1, 13):
                                    try:
                                        c_resp = await hass.async_add_executor_job(
                                            api_client.get_device_stat,
                                            dev_sn,
                                            f"ls{idx}",
                                            today_str,
                                            today_str,
                                            "day",
                                        )
                                        c_total = (c_resp.get("data") or {}).get("total")
                                        if c_total is not None:
                                            totals[idx] = float(c_total)
                                    except Exception as stat_err:
                                        _LOGGER.debug(
                                            "Failed to fetch ls%d stats for %s: %s",
                                            idx,
                                            dev_id,
                                            stat_err,
                                        )
                                if totals:
                                    cache["circuit_totals_kwh"] = totals
                                cache["last_fetch"] = now_mono
                        flatten_sts_properties(
                            properties,
                            today_stats=today_stats,
                            carbon_stats=carbon_stats,
                            cutoff_stats=cache["cutoff_stats"],
                            circuit_totals_kwh=cache["circuit_totals_kwh"],
                        )
                    properties["last_updated"] = dt_util.now()
                    return properties
            except JackeryAuthenticationError as err:
                raise UpdateFailed(f"Authentication error: {err}")
            except Exception as err:
                raise UpdateFailed(f"Error communicating with API: {err}")

        coordinator = DataUpdateCoordinator(
            hass,
            _LOGGER,
            name=f"Jackery {device_name}",
            update_method=_async_update_data,
            update_interval=timedelta(seconds=POLLING_INTERVAL_SEC),
        )
        await coordinator.async_config_entry_first_refresh()
        coordinators[device_id] = coordinator

        if sts_device and device_sn and api._token:
            user_id = decode_jwt_user_id(api._token) or (
                str(device["userId"]) if device.get("userId") else None
            )
            if user_id:
                mqtt_client = JackeryMQTTClient(
                    user_id=user_id,
                    token=api._token,
                    device_sn=device_sn,
                )
                try:
                    await hass.async_add_executor_job(mqtt_client.connect)
                    mqtt_clients[device_id] = mqtt_client
                except Exception as mqtt_err:
                    _LOGGER.warning(
                        "Failed to start Jackery MQTT client for %s: %s",
                        device_id,
                        mqtt_err,
                    )

    hass.data[DOMAIN][entry.entry_id] = {
        "coordinators": coordinators,
        "devices": devices,
        "mqtt_clients": mqtt_clients,
    }

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        entry_data = hass.data[DOMAIN].pop(entry.entry_id, {})
        for mqtt_client in entry_data.get("mqtt_clients", {}).values():
            await hass.async_add_executor_job(mqtt_client.disconnect)

    return unload_ok

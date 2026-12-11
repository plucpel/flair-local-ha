"""The Flair Local integration."""

from __future__ import annotations

import logging

from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import Event, HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .const import CONF_GWT, CONF_PORT, DEFAULT_GWT, DEFAULT_PORT, PLATFORMS
from .coordinator import FlairLocalConfigEntry, FlairLocalHub

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: FlairLocalConfigEntry) -> bool:
    """Set up Flair Local from a config entry."""
    port = int(entry.options.get(CONF_PORT, entry.data.get(CONF_PORT, DEFAULT_PORT)))
    gwt = str(entry.options.get(CONF_GWT, entry.data.get(CONF_GWT, DEFAULT_GWT)))

    hub = FlairLocalHub(hass, entry, port=port, gwt=gwt)
    try:
        await hub.async_start()
    except OSError as err:
        raise ConfigEntryNotReady(f"Unable to bind Flair Local HTTP server on port {port}: {err}") from err

    entry.runtime_data = hub

    async def _async_stop_on_shutdown(_event: Event) -> None:
        await hub.async_stop()

    entry.async_on_unload(
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, _async_stop_on_shutdown)
    )
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_reload_entry(hass: HomeAssistant, entry: FlairLocalConfigEntry) -> None:
    """Reload Flair Local when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: FlairLocalConfigEntry) -> bool:
    """Unload a Flair Local config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        await entry.runtime_data.async_stop()
    return unload_ok

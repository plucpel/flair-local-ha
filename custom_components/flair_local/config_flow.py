"""Config flow for Flair Local integration."""

from __future__ import annotations

import socket
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback

from .const import CONF_GWT, CONF_PORT, DEFAULT_GWT, DEFAULT_PORT, DOMAIN


def _is_port_available(port: int) -> bool:
    """Check whether TCP port can be bound on 0.0.0.0."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind(("0.0.0.0", port))
        return True
    except OSError:
        return False
    finally:
        sock.close()


class FlairLocalConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Flair Local."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle initial setup step."""
        errors: dict[str, str] = {}

        if user_input is not None:
            port = int(user_input[CONF_PORT])
            gwt = str(user_input[CONF_GWT]).strip() or DEFAULT_GWT

            await self.async_set_unique_id(f"{DOMAIN}_{port}")
            self._abort_if_unique_id_configured()

            available = await self.hass.async_add_executor_job(_is_port_available, port)
            if not available:
                errors[CONF_PORT] = "port_in_use"
            else:
                return self.async_create_entry(
                    title=f"Flair Local (:{port})",
                    data={CONF_PORT: port, CONF_GWT: gwt},
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_PORT, default=DEFAULT_PORT): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=65535)
                ),
                vol.Optional(CONF_GWT, default=DEFAULT_GWT): str,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow handler."""
        return FlairLocalOptionsFlow()


class FlairLocalOptionsFlow(OptionsFlow):
    """Handle options flow for Flair Local."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage Flair Local options."""
        if user_input is not None:
            return self.async_create_entry(
                title="",
                data={
                    CONF_PORT: int(user_input[CONF_PORT]),
                    CONF_GWT: str(user_input[CONF_GWT]).strip() or DEFAULT_GWT,
                },
            )

        current_port = self.config_entry.options.get(
            CONF_PORT, self.config_entry.data.get(CONF_PORT, DEFAULT_PORT)
        )
        current_gwt = self.config_entry.options.get(
            CONF_GWT, self.config_entry.data.get(CONF_GWT, DEFAULT_GWT)
        )

        schema = vol.Schema(
            {
                vol.Required(CONF_PORT, default=current_port): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=65535)
                ),
                vol.Optional(CONF_GWT, default=current_gwt): str,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)

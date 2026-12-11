"""Embedded aiohttp HTTP server implementing the Flair Puck local API."""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Any

from aiohttp import web

if TYPE_CHECKING:
    from .coordinator import FlairLocalHub

_LOGGER = logging.getLogger(__name__)


def _compact_json_response(payload: Any, status: int = 200) -> web.Response:
    """Serialize compact JSON (no spaces) for ESP8266 parser compatibility."""
    body = json.dumps(payload, separators=(",", ":"))
    return web.Response(
        text=body,
        status=status,
        content_type="application/json",
        headers={"Connection": "close"},
    )


class FlairLocalServer:
    """Lightweight plain-HTTP server speaking the Flair Puck v7 protocol."""

    def __init__(self, hub: FlairLocalHub, port: int) -> None:
        self._hub = hub
        self._port = port
        self._app = web.Application()
        self._app.router.add_post("/oauth/token", self._handle_oauth_token)
        self._app.router.add_post("/puck-api/system-state", self._handle_system_state)
        self._app.router.add_post("/puck-api/sensor-readings", self._handle_sensor_readings)
        self._app.router.add_get("/health", self._handle_health)
        self._runner: web.AppRunner | None = None
        self._site: web.TCPSite | None = None

    @property
    def port(self) -> int:
        """Return configured listen port."""
        return self._port

    async def async_start(self) -> None:
        """Start listening on 0.0.0.0:<port>."""
        self._runner = web.AppRunner(self._app, access_log=None)
        await self._runner.setup()
        self._site = web.TCPSite(
            self._runner,
            host="0.0.0.0",
            port=self._port,
            reuse_address=True,
        )
        await self._site.start()
        _LOGGER.info("Flair Local HTTP server listening on 0.0.0.0:%s", self._port)

    async def async_stop(self) -> None:
        """Shut down the HTTP server cleanly."""
        if self._site is not None:
            await self._site.stop()
            self._site = None
        if self._runner is not None:
            await self._runner.cleanup()
            self._runner = None
        _LOGGER.info("Flair Local HTTP server on port %s stopped", self._port)

    async def _handle_health(self, request: web.Request) -> web.Response:
        """Simple local health endpoint for diagnostics."""
        return _compact_json_response(
            {
                "status": "ok",
                "pucks": len(self._hub.pucks),
                "vents": len(self._hub.vents),
            }
        )

    async def _handle_oauth_token(self, request: web.Request) -> web.Response:
        """Handle POST /oauth/token from Gateway Puck."""
        _LOGGER.debug("OAuth token request from %s", request.remote)
        return _compact_json_response(
            {
                "access_token": "flair-local-token",
                "token_type": "Bearer",
                "expires_in": 31536000,
            }
        )

    async def _handle_system_state(self, request: web.Request) -> web.Response:
        """Handle POST /puck-api/system-state?version=7 from Gateway Puck."""
        try:
            raw = await request.text()
            data = json.loads(raw) if raw else {}
        except Exception as err:
            _LOGGER.warning("Invalid JSON on /puck-api/system-state from %s: %s", request.remote, err)
            return _compact_json_response({"pucks": [], "vents": [], "bridges": []})

        puck_uuids = data.get("puck_uuids") or []
        vent_uuids = data.get("vent_uuids") or []
        response_payload = await self._hub.async_handle_system_state(
            puck_uuids=puck_uuids,
            vent_uuids=vent_uuids,
            remote_ip=request.remote,
        )
        return _compact_json_response(response_payload)

    async def _handle_sensor_readings(self, request: web.Request) -> web.Response:
        """Handle POST /puck-api/sensor-readings?version=7 from Gateway Puck."""
        try:
            raw = await request.text()
            data = json.loads(raw) if raw else {}
        except Exception as err:
            _LOGGER.warning("Invalid JSON on /puck-api/sensor-readings from %s: %s", request.remote, err)
            return _compact_json_response({})

        await self._hub.async_handle_sensor_readings(
            puck_statuses=data.get("puck_statuses") or [],
            vent_statuses=data.get("vent_statuses") or [],
            remote_ip=request.remote,
        )
        return _compact_json_response({})

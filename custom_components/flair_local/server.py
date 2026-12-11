"""Embedded asyncio plain-HTTP server implementing the Flair Puck local API.

Uses stdlib asyncio.start_server instead of aiohttp.web because Flair's ESP8266
firmware sends duplicate `User-Agent` headers on every request, which aiohttp's
strict llhttp parser rejects with HTTP 400.
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from .coordinator import FlairLocalHub

_LOGGER = logging.getLogger(__name__)

_MAX_HEADER_BYTES = 16384
_MAX_BODY_BYTES = 1048576
_READ_TIMEOUT = 10.0


def _build_http_response(payload: Any, status: int = 200, reason: str = "OK") -> bytes:
    """Build a compact-JSON HTTP/1.1 response compatible with Flair's ESP8266 parser."""
    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    header = (
        f"HTTP/1.1 {status} {reason}\r\n"
        f"Content-Type: application/json\r\n"
        f"Content-Length: {len(body)}\r\n"
        f"Connection: close\r\n"
        f"\r\n"
    ).encode("ascii")
    return header + body


class FlairLocalServer:
    """Lightweight plain-HTTP server speaking the Flair Puck v7 protocol."""

    def __init__(self, hub: FlairLocalHub, port: int) -> None:
        self._hub = hub
        self._port = port
        self._server: asyncio.AbstractServer | None = None

    @property
    def port(self) -> int:
        """Return configured listen port."""
        return self._port

    async def async_start(self) -> None:
        """Start listening on 0.0.0.0:<port>."""
        self._server = await asyncio.start_server(
            self._handle_connection,
            host="0.0.0.0",
            port=self._port,
            reuse_address=True,
        )
        _LOGGER.info("Flair Local HTTP server listening on 0.0.0.0:%s", self._port)

    async def async_stop(self) -> None:
        """Shut down the HTTP server cleanly."""
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None
        _LOGGER.info("Flair Local HTTP server on port %s stopped", self._port)

    async def _handle_connection(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        """Read one HTTP/1.x request tolerating duplicate headers, dispatch, and close."""
        peer = writer.get_extra_info("peername")
        remote_ip = peer[0] if isinstance(peer, tuple) and peer else None
        try:
            raw_head = await asyncio.wait_for(
                reader.readuntil(b"\r\n\r\n"),
                timeout=_READ_TIMEOUT,
            )
            if len(raw_head) > _MAX_HEADER_BYTES:
                writer.write(_build_http_response({"error": "headers too large"}, 431, "Request Header Fields Too Large"))
                await writer.drain()
                return

            lines = raw_head[:-4].split(b"\r\n")
            if not lines:
                return

            request_line = lines[0].decode("latin1", errors="replace").strip()
            parts = request_line.split(" ")
            if len(parts) < 2:
                writer.write(_build_http_response({"error": "bad request"}, 400, "Bad Request"))
                await writer.drain()
                return

            method = parts[0].upper()
            raw_target = parts[1]
            path = urlsplit(raw_target).path

            content_length = 0
            for hline in lines[1:]:
                if b":" not in hline:
                    continue
                hname, hval = hline.split(b":", 1)
                if hname.strip().lower() == b"content-length":
                    try:
                        content_length = max(0, int(hval.strip()))
                    except ValueError:
                        content_length = 0

            if content_length > _MAX_BODY_BYTES:
                writer.write(_build_http_response({"error": "payload too large"}, 413, "Payload Too Large"))
                await writer.drain()
                return

            body_bytes = b""
            if content_length > 0:
                body_bytes = await asyncio.wait_for(
                    reader.readexactly(content_length),
                    timeout=_READ_TIMEOUT,
                )

            response = await self._dispatch(method, path, body_bytes, remote_ip)
            writer.write(response)
            await writer.drain()
        except (asyncio.IncompleteReadError, asyncio.TimeoutError, ConnectionResetError):
            pass
        except Exception as err:
            _LOGGER.warning("Error handling Flair Local request from %s: %s", remote_ip, err)
            try:
                writer.write(_build_http_response({"error": "internal error"}, 500, "Internal Server Error"))
                await writer.drain()
            except Exception:
                pass
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass

    async def _dispatch(
        self,
        method: str,
        path: str,
        body_bytes: bytes,
        remote_ip: str | None,
    ) -> bytes:
        """Route a parsed HTTP request to the hub."""
        if method == "GET" and path == "/health":
            return _build_http_response(
                {
                    "status": "ok",
                    "pucks": len(self._hub.pucks),
                    "vents": len(self._hub.vents),
                }
            )

        if method == "POST" and path == "/oauth/token":
            _LOGGER.info("Flair Puck OAuth token issued to %s", remote_ip)
            return _build_http_response(
                {
                    "access_token": "flair-local-token",
                    "token_type": "Bearer",
                    "expires_in": 31536000,
                }
            )

        if method == "POST" and path == "/puck-api/system-state":
            try:
                data = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
            except Exception as err:
                _LOGGER.warning("Invalid JSON on /puck-api/system-state from %s: %s", remote_ip, err)
                return _build_http_response({"pucks": [], "vents": [], "bridges": []})

            response_payload = await self._hub.async_handle_system_state(
                puck_uuids=data.get("puck_uuids") or [],
                vent_uuids=data.get("vent_uuids") or [],
                remote_ip=remote_ip,
            )
            return _build_http_response(response_payload)

        if method == "POST" and path == "/puck-api/sensor-readings":
            try:
                data = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
            except Exception as err:
                _LOGGER.warning("Invalid JSON on /puck-api/sensor-readings from %s: %s", remote_ip, err)
                return _build_http_response({})

            await self._hub.async_handle_sensor_readings(
                puck_statuses=data.get("puck_statuses") or [],
                vent_statuses=data.get("vent_statuses") or [],
                remote_ip=remote_ip,
            )
            return _build_http_response({})

        return _build_http_response({"error": "not found"}, 404, "Not Found")

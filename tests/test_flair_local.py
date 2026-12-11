"""End-to-end live TCP/HTTP protocol and persistence tests for Flair Local."""

from __future__ import annotations

import asyncio
import json
import pathlib
import sys
import types


def _install_stubs() -> list[tuple[str, tuple]]:
    dispatched: list[tuple[str, tuple]] = []

    ha_mod = types.ModuleType("homeassistant")
    ha_const = types.ModuleType("homeassistant.const")

    class Platform:
        COVER = "cover"
        SENSOR = "sensor"
        SWITCH = "switch"
        SELECT = "select"
        NUMBER = "number"

    ha_const.Platform = Platform
    ha_const.EVENT_HOMEASSISTANT_STOP = "homeassistant_stop"

    ha_exc = types.ModuleType("homeassistant.exceptions")

    class ConfigEntryNotReady(Exception):
        pass

    ha_exc.ConfigEntryNotReady = ConfigEntryNotReady

    ha_cfg = types.ModuleType("homeassistant.config_entries")

    class ConfigEntry:
        def __init__(self, entry_id: str = "test_entry") -> None:
            self.entry_id = entry_id

        def __class_getitem__(cls, item):
            return cls

    ha_cfg.ConfigEntry = ConfigEntry

    ha_core = types.ModuleType("homeassistant.core")
    ha_core.HomeAssistant = object
    ha_core.Event = object
    ha_core.callback = lambda fn: fn

    ha_helpers = types.ModuleType("homeassistant.helpers")
    ha_disp = types.ModuleType("homeassistant.helpers.dispatcher")
    ha_disp.async_dispatcher_send = lambda hass, sig, *args: dispatched.append((sig, args))
    ha_disp.async_dispatcher_connect = lambda hass, sig, cb: (lambda: None)

    ha_store = types.ModuleType("homeassistant.helpers.storage")

    class FakeStore:
        def __init__(self, hass, version, key) -> None:
            self.data = None

        def __class_getitem__(cls, item):
            return cls

        async def async_load(self):
            return self.data

        async def async_save(self, data) -> None:
            self.data = data

    ha_store.Store = FakeStore

    for name, mod in {
        "homeassistant": ha_mod,
        "homeassistant.const": ha_const,
        "homeassistant.exceptions": ha_exc,
        "homeassistant.config_entries": ha_cfg,
        "homeassistant.core": ha_core,
        "homeassistant.helpers": ha_helpers,
        "homeassistant.helpers.dispatcher": ha_disp,
        "homeassistant.helpers.storage": ha_store,
    }.items():
        sys.modules[name] = mod

    return dispatched


async def _raw_http(port: int, raw_request: bytes) -> tuple[int, bytes, bytes]:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(raw_request)
    await writer.drain()
    data = await reader.read()
    writer.close()
    await writer.wait_closed()
    head, body = data.split(b"\r\n\r\n", 1)
    status = int(head.split(b"\r\n", 1)[0].split(b" ")[1])
    return status, head, body


async def run_tests() -> None:
    dispatched = _install_stubs()
    repo_root = pathlib.Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(repo_root))

    from homeassistant.config_entries import ConfigEntry
    from custom_components.flair_local.coordinator import FlairLocalHub, decode_svo_voltage

    port = 18091
    hub = FlairLocalHub(hass=object(), entry=ConfigEntry(), port=port, gwt="00000001")
    await hub.server.async_start()

    try:
        # 1. Voltage decoder
        assert decode_svo_voltage(23831) == 2.79
        assert decode_svo_voltage(25899) == 2.99
        assert decode_svo_voltage(11606) == 3.42

        puck_id = "00000000-0000-0000-0000-000000000001"
        vent_id = "00000000-0000-0000-0000-000000000002"

        # 2. Exact Flair Puck OAuth request WITH duplicate User-Agent headers!
        oauth_body = b"grant_type=client_credentials&client_id=flair-local&client_secret=flair-local"
        oauth_req = (
            b"POST /oauth/token HTTP/1.1\r\n"
            b"Host: 127.0.0.1:18091\r\n"
            b"Connection: close\r\n"
            b"User-Agent: FlairPuck/1.0\r\n"
            b"Content-Type: application/x-www-form-urlencoded\r\n"
            b"Accept: application/json\r\n"
            b"User-Agent: Puck 00000000-0000-0000-0000-000000000001\r\n"
            b"Content-Length: " + str(len(oauth_body)).encode() + b"\r\n\r\n" + oauth_body
        )
        status, head, body = await _raw_http(port, oauth_req)
        assert status == 200, f"Expected 200 on duplicate User-Agent, got {status}"
        assert b": " not in body and b", " not in body, f"Whitespace in OAuth JSON: {body!r}"
        assert b"Connection: close" in head
        assert json.loads(body)["access_token"] == "flair-local-token"

        # 3. Initial system-state WITH duplicate User-Agent headers
        sys_body = json.dumps({"puck_uuids": [puck_id], "vent_uuids": [vent_id]}).encode()
        sys_req = (
            b"POST /puck-api/system-state?version=7 HTTP/1.1\r\n"
            b"Host: 127.0.0.1:18091\r\n"
            b"Connection: close\r\n"
            b"User-Agent: FlairPuck/1.0\r\n"
            b"Content-Type: application/json\r\n"
            b"Accept: application/json\r\n"
            b"User-Agent: FlairPuck/1.0\r\n"
            b"Authorization: Bearer flair-local-token\r\n"
            b"Content-Length: " + str(len(sys_body)).encode() + b"\r\n\r\n" + sys_body
        )
        status, _, body1 = await _raw_http(port, sys_req)
        assert status == 200
        assert b": " not in body1
        r1 = json.loads(body1)
        assert r1["pucks"][0]["gwt"] == "00000001"
        assert r1["pucks"][0]["smo"] is False
        assert all(r1["pucks"][0][k] == 0 for k in ("fas", "faw", "fab", "fss", "fsw", "fsb"))
        assert r1["vents"] == []
        assert len(dispatched) == 2

        # 4. Sensor readings WITH duplicate User-Agent headers
        sr_body = json.dumps(
            {
                "puck_statuses": [
                    {
                        "id": puck_id,
                        "tem": 2800,
                        "dte": 2223,
                        "pre": 9885,
                        "hum": 25,
                        "lig": 1,
                        "rss": -36,
                        "svo": 11606,
                        "fvs": 159,
                        "fvw": 152,
                        "mve": 32,
                    }
                ],
                "vent_statuses": [
                    {
                        "id": vent_id,
                        "tem": 2039,
                        "pre": 9950,
                        "rss": -55,
                        "svo": 25899,
                        "pop": 100,
                        "mrt": 762,
                        "mve": 2,
                        "lst": 0,
                        "fvs": 258,
                        "moc": 1034,
                    }
                ],
            }
        ).encode()
        sr_req = (
            b"POST /puck-api/sensor-readings?version=7 HTTP/1.1\r\n"
            b"Host: 127.0.0.1:18091\r\n"
            b"Connection: close\r\n"
            b"User-Agent: FlairPuck/1.0\r\n"
            b"Content-Type: application/json\r\n"
            b"User-Agent: FlairPuck/1.0\r\n"
            b"Content-Length: " + str(len(sr_body)).encode() + b"\r\n\r\n" + sr_body
        )
        status, _, body_sr = await _raw_http(port, sr_req)
        assert status == 200 and body_sr == b"{}"
        assert hub.vents[vent_id].target_pop == 100

        # 5. Command vent position & verify updated pop + dsi
        _, _, body2 = await _raw_http(port, sys_req)
        old_dsi = json.loads(body2)["vents"][0]["dsi"]
        await hub.async_set_vent_position(vent_id, 50)
        _, _, body3 = await _raw_http(port, sys_req)
        r3 = json.loads(body3)
        assert r3["vents"][0]["pop"] == 50
        assert r3["vents"][0]["dsi"] != old_dsi

        # 6. Setup Mode & Identify LED
        await hub.async_set_puck_setup_mode(puck_id, True)
        _, _, body4 = await _raw_http(port, sys_req)
        r4 = json.loads(body4)
        assert r4["pucks"][0]["smo"] is True
        assert 1 <= r4["vents"][0]["lst"] <= 8

        await hub.async_set_puck_setup_mode(puck_id, False)
        await hub.async_set_vent_identify(vent_id, True)
        _, _, body5 = await _raw_http(port, sys_req)
        r5 = json.loads(body5)
        assert r5["pucks"][0]["smo"] is False
        assert 1 <= r5["vents"][0]["lst"] <= 8

        # 7. Health endpoint
        status, _, hbody = await _raw_http(
            port, b"GET /health HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n"
        )
        assert status == 200
        assert json.loads(hbody) == {"status": "ok", "pucks": 1, "vents": 1}

        # 8. Persistence round-trip
        hub2 = FlairLocalHub(hass=object(), entry=ConfigEntry(), port=port + 1, gwt="00000001")
        hub2._store.data = hub._store.data
        await hub2.async_load_storage()
        assert hub2.vents[vent_id].target_pop == 50

        print("ALL LIVE TCP/HTTP FLAIR LOCAL TESTS PASSED!")
    finally:
        await hub.server.async_stop()


if __name__ == "__main__":
    asyncio.run(run_tests())

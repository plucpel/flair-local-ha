"""Protocol, HTTP handler, and persistence tests for Flair Local."""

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

    aio_mod = types.ModuleType("aiohttp")
    web_mod = types.ModuleType("aiohttp.web")

    class FakeApp:
        def __init__(self) -> None:
            self.routes = {}
            self.router = types.SimpleNamespace(
                add_post=lambda p, h: self.routes.__setitem__(("POST", p), h),
                add_get=lambda p, h: self.routes.__setitem__(("GET", p), h),
            )

    class FakeResponse:
        def __init__(self, text="", status=200, content_type="", headers=None) -> None:
            self.text = text
            self.status = status
            self.content_type = content_type
            self.headers = headers or {}

    web_mod.Application = FakeApp
    web_mod.Response = FakeResponse
    web_mod.Request = object
    web_mod.AppRunner = object
    web_mod.TCPSite = object
    aio_mod.web = web_mod

    for name, mod in {
        "homeassistant": ha_mod,
        "homeassistant.const": ha_const,
        "homeassistant.exceptions": ha_exc,
        "homeassistant.config_entries": ha_cfg,
        "homeassistant.core": ha_core,
        "homeassistant.helpers": ha_helpers,
        "homeassistant.helpers.dispatcher": ha_disp,
        "homeassistant.helpers.storage": ha_store,
        "aiohttp": aio_mod,
        "aiohttp.web": web_mod,
    }.items():
        sys.modules[name] = mod

    return dispatched


class FakeReq:
    def __init__(self, payload, remote: str = "192.0.2.10") -> None:
        self._payload = payload if isinstance(payload, str) else json.dumps(payload)
        self.remote = remote

    async def text(self) -> str:
        return self._payload


async def run_tests() -> None:
    dispatched = _install_stubs()
    repo_root = pathlib.Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(repo_root))

    from homeassistant.config_entries import ConfigEntry
    from custom_components.flair_local.coordinator import FlairLocalHub, decode_svo_voltage

    hub = FlairLocalHub(hass=object(), entry=ConfigEntry(), port=18089, gwt="00000001")

    # 1. Voltage decoder
    assert decode_svo_voltage(23831) == 2.79
    assert decode_svo_voltage(25899) == 2.99
    assert decode_svo_voltage(11606) == 3.42

    puck_id = "00000000-0000-0000-0000-000000000001"
    vent_id = "00000000-0000-0000-0000-000000000002"

    # 2. OAuth endpoint returns compact JSON (no whitespace for ESP8266 parser)
    oauth_h = hub.server._app.routes[("POST", "/oauth/token")]
    resp = await oauth_h(FakeReq("grant_type=client_credentials"))
    assert resp.status == 200
    assert ": " not in resp.text and ", " not in resp.text
    assert resp.headers.get("Connection") == "close"
    assert json.loads(resp.text)["access_token"] == "flair-local-token"

    # 3. Initial system-state discovers devices without moving uninitialized vent
    sys_h = hub.server._app.routes[("POST", "/puck-api/system-state")]
    resp1 = await sys_h(FakeReq({"puck_uuids": [puck_id], "vent_uuids": [vent_id]}))
    assert ": " not in resp1.text
    r1 = json.loads(resp1.text)
    assert r1["pucks"][0]["gwt"] == "00000001"
    assert r1["pucks"][0]["smo"] is False
    assert all(r1["pucks"][0][k] == 0 for k in ("fas", "faw", "fab", "fss", "fsw", "fsb"))
    assert r1["vents"] == []
    assert len(dispatched) == 2

    # 4. Sensor readings seeds target_pop from reported position
    read_h = hub.server._app.routes[("POST", "/puck-api/sensor-readings")]
    resp_r = await read_h(
        FakeReq(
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
        )
    )
    assert resp_r.status == 200 and resp_r.text == "{}"
    assert hub.vents[vent_id].target_pop == 100

    # 5. Command vent position -> updates pop and dsi
    r2 = json.loads((await sys_h(FakeReq({"puck_uuids": [puck_id], "vent_uuids": [vent_id]}))).text)
    old_dsi = r2["vents"][0]["dsi"]
    await hub.async_set_vent_position(vent_id, 50)
    r3 = json.loads((await sys_h(FakeReq({"puck_uuids": [puck_id], "vent_uuids": [vent_id]}))).text)
    assert r3["vents"][0]["pop"] == 50
    assert r3["vents"][0]["dsi"] != old_dsi

    # 6. Setup Mode toggles puck.smo and vent.lst
    await hub.async_set_puck_setup_mode(puck_id, True)
    r4 = json.loads((await sys_h(FakeReq({"puck_uuids": [puck_id], "vent_uuids": [vent_id]}))).text)
    assert r4["pucks"][0]["smo"] is True
    assert 1 <= r4["vents"][0]["lst"] <= 8

    await hub.async_set_puck_setup_mode(puck_id, False)
    await hub.async_set_vent_identify(vent_id, True)
    r5 = json.loads((await sys_h(FakeReq({"puck_uuids": [puck_id], "vent_uuids": [vent_id]}))).text)
    assert r5["pucks"][0]["smo"] is False
    assert 1 <= r5["vents"][0]["lst"] <= 8

    # 7. Storage persistence round-trip
    hub2 = FlairLocalHub(hass=object(), entry=ConfigEntry(), port=18089, gwt="00000001")
    hub2._store.data = hub._store.data
    await hub2.async_load_storage()
    assert hub2.vents[vent_id].target_pop == 50

    print("ALL FLAIR LOCAL TESTS PASSED!")


if __name__ == "__main__":
    asyncio.run(run_tests())

"""Coordinator / state hub for Flair Local devices."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
from typing import Any, Callable
import uuid

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store

from .const import (
    DEFAULT_GWT,
    DEFAULT_PUCK_SETTINGS,
    DOMAIN,
    SIGNAL_NEW_PUCK,
    SIGNAL_NEW_VENT,
    STALE_AFTER_SECONDS,
    STORAGE_KEY_PREFIX,
    STORAGE_VERSION,
)
from .server import FlairLocalServer

_LOGGER = logging.getLogger(__name__)


def _new_dsi() -> str:
    return str(uuid.uuid4())


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def decode_svo_voltage(svo: int | None) -> float | None:
    """Extract battery/system voltage (V) from Flair bit-packed svo field."""
    if svo is None:
        return None
    return round((int(svo) & 0x3FF) / 100.0, 2)


@dataclass
class PuckState:
    """Live + desired state for a Flair Gateway Puck."""

    device_id: str
    dsi: str = field(default_factory=_new_dsi)
    # Desired settings sent in system-state
    smo: bool = False
    tds: str = str(DEFAULT_PUCK_SETTINGS["tds"])
    pdc: str = str(DEFAULT_PUCK_SETTINGS["pdc"])
    sbl: int = int(DEFAULT_PUCK_SETTINGS["sbl"])
    sbh: int = int(DEFAULT_PUCK_SETTINGS["sbh"])
    toc: int = int(DEFAULT_PUCK_SETTINGS["toc"])
    hcm: str = str(DEFAULT_PUCK_SETTINGS["hcm"])
    omo: str = str(DEFAULT_PUCK_SETTINGS["omo"])
    spl: str = str(DEFAULT_PUCK_SETTINGS["spl"])
    dtc: int = int(DEFAULT_PUCK_SETTINGS["dtc"])
    dtf: int = int(DEFAULT_PUCK_SETTINGS["dtf"])
    rim: int = int(DEFAULT_PUCK_SETTINGS["rim"])
    lls: int = int(DEFAULT_PUCK_SETTINGS["lls"])
    # Live telemetry from sensor-readings
    tem: int | None = None      # Raw internal temp * 100 (C)
    dit: int | None = None      # Die temp * 100 (C)
    dte: int | None = None      # Display temp * 100 (C)
    pre: int | None = None      # Pressure * 100 (kPa)
    hum: int | None = None      # Relative humidity (%)
    lig: int | None = None      # Ambient light
    rss: int | None = None      # Wi-Fi RSSI (dBm)
    svo: int | None = None      # Bit-packed voltage
    fvs: int | None = None      # Sub-GHz MCU firmware version
    fvw: int | None = None      # Wi-Fi ESP8266 firmware version
    fvb: int | None = None      # Bootloader firmware version
    mve: int | None = None      # Hardware/model version
    iap: bool | None = None     # Is active/powered
    remote_ip: str | None = None
    last_seen: datetime | None = None

    @property
    def short_id(self) -> str:
        return self.device_id[:4]

    @property
    def is_available(self) -> bool:
        if self.last_seen is None:
            return False
        return (_utc_now() - self.last_seen).total_seconds() <= STALE_AFTER_SECONDS

    def to_persist_dict(self) -> dict[str, Any]:
        return {
            "dsi": self.dsi,
            "smo": self.smo,
            "tds": self.tds,
            "pdc": self.pdc,
            "sbl": self.sbl,
            "sbh": self.sbh,
            "toc": self.toc,
            "hcm": self.hcm,
            "omo": self.omo,
            "spl": self.spl,
            "dtc": self.dtc,
            "dtf": self.dtf,
            "rim": self.rim,
            "lls": self.lls,
        }

    def to_system_state(self, gwt: str) -> dict[str, Any]:
        """Serialize Puck desired state for POST /puck-api/system-state?version=7."""
        return {
            "id": self.device_id,
            "dsi": self.dsi,
            "gwt": gwt,
            "smo": self.smo,
            "dtc": self.dtc,
            "dtf": self.dtf,
            "tds": self.tds,
            "pdc": self.pdc,
            "sbl": self.sbl,
            "sbh": self.sbh,
            "toc": self.toc,
            "hcm": self.hcm,
            "omo": self.omo,
            "spl": self.spl,
            "rim": self.rim,
            "lls": self.lls,
            "ise": False,
            "iap": False,
            "ido": False,
            "dmo": 0,
            "txp": None,
            "idi": {},
            "bim": 4095,
            "hof": 0,
            "sal": 0,
            "sah": 0,
            # Pin all OTA fields to 0 so the Puck never attempts firmware updates.
            "fas": 0,
            "faw": 0,
            "fab": 0,
            "fss": 0,
            "fsw": 0,
            "fsb": 0,
        }


@dataclass
class VentState:
    """Live + desired state for a Flair Smart Vent."""

    device_id: str
    dsi: str = field(default_factory=_new_dsi)
    # Desired state sent in system-state (None until known or commanded)
    target_pop: int | None = None
    identify_led: bool = False
    led_pattern: int = 1
    # Live telemetry from sensor-readings
    pop: int | None = None      # Reported percent open (0-100)
    tem: int | None = None      # Duct temp * 100 (C)
    pre: int | None = None      # Duct pressure * 100 (kPa)
    rss: int | None = None      # Sub-GHz RF RSSI (dBm)
    svo: int | None = None      # Bit-packed battery voltage
    mrt: int | None = None      # Motor run time
    moc: int | None = None      # Motor current
    mve: int | None = None      # Hardware version (1 or 2)
    fvs: int | None = None      # Firmware version
    lst: int | None = None      # Reported LED state
    last_seen: datetime | None = None

    @property
    def short_id(self) -> str:
        return self.device_id[:4]

    @property
    def is_available(self) -> bool:
        if self.last_seen is None:
            return False
        return (_utc_now() - self.last_seen).total_seconds() <= STALE_AFTER_SECONDS

    def to_persist_dict(self) -> dict[str, Any]:
        return {
            "dsi": self.dsi,
            "target_pop": self.target_pop,
            "led_pattern": self.led_pattern,
            "mve": self.mve,
        }

    def to_system_state(self, setup_mode: bool) -> dict[str, Any] | None:
        """Serialize Vent desired state for POST /puck-api/system-state?version=7."""
        effective_pop = self.target_pop if self.target_pop is not None else self.pop
        if effective_pop is None and not (setup_mode or self.identify_led):
            # Do not command a brand-new vent until we know its current position
            # or the user explicitly sends a command.
            return None

        is_v2 = self.mve == 2
        lst_val: int | None = self.led_pattern if (setup_mode or self.identify_led) else None
        payload: dict[str, Any] = {
            "id": self.device_id,
            "dsi": self.dsi,
            "ldc": "switch",
            "mst": 20,
            "rim": 72,
            "mdc": 62 if is_v2 else 72,
            "mod": 400,
            "lls": 65 if is_v2 else 1,
            "txp": 8 if is_v2 else None,
            "dmo": None,
            "mmr": None,
            "lst": lst_val,
        }
        if effective_pop is not None:
            payload["pop"] = max(0, min(100, int(effective_pop)))
        return payload


class FlairLocalHub:
    """Manages local Flair server, state persistence, and entity notifications."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, port: int, gwt: str) -> None:
        self.hass = hass
        self.entry = entry
        self.port = port
        self.gwt = gwt or DEFAULT_GWT
        self.pucks: dict[str, PuckState] = {}
        self.vents: dict[str, VentState] = {}
        self._listeners: set[Callable[[], None]] = set()
        self._store: Store[dict[str, Any]] = Store(
            hass,
            STORAGE_VERSION,
            f"{STORAGE_KEY_PREFIX}_{entry.entry_id}",
        )
        self.server = FlairLocalServer(self, port=port)

    @property
    def any_setup_mode(self) -> bool:
        """Return True if any Gateway Puck has Setup Mode enabled."""
        return any(p.smo for p in self.pucks.values())

    def async_add_listener(self, update_callback: Callable[[], None]) -> Callable[[], None]:
        """Register an entity update listener."""
        self._listeners.add(update_callback)

        @callback
        def _remove() -> None:
            self._listeners.discard(update_callback)

        return _remove

    @callback
    def _notify_listeners(self) -> None:
        for listener in list(self._listeners):
            listener()

    async def async_load_storage(self) -> None:
        """Restore persisted Pucks, Vents, and commanded targets from HA storage."""
        stored = await self._store.async_load()
        if not isinstance(stored, dict):
            return

        for pid, pdata in (stored.get("pucks") or {}).items():
            if not isinstance(pdata, dict):
                continue
            self.pucks[pid] = PuckState(
                device_id=pid,
                dsi=pdata.get("dsi") or _new_dsi(),
                smo=bool(pdata.get("smo", False)),
                tds=str(pdata.get("tds", DEFAULT_PUCK_SETTINGS["tds"])),
                pdc=str(pdata.get("pdc", DEFAULT_PUCK_SETTINGS["pdc"])),
                sbl=int(pdata.get("sbl", DEFAULT_PUCK_SETTINGS["sbl"])),
                sbh=int(pdata.get("sbh", DEFAULT_PUCK_SETTINGS["sbh"])),
                toc=int(pdata.get("toc", DEFAULT_PUCK_SETTINGS["toc"])),
                hcm=str(pdata.get("hcm", DEFAULT_PUCK_SETTINGS["hcm"])),
                omo=str(pdata.get("omo", DEFAULT_PUCK_SETTINGS["omo"])),
                spl=str(pdata.get("spl", DEFAULT_PUCK_SETTINGS["spl"])),
                dtc=int(pdata.get("dtc", DEFAULT_PUCK_SETTINGS["dtc"])),
                dtf=int(pdata.get("dtf", DEFAULT_PUCK_SETTINGS["dtf"])),
                rim=int(pdata.get("rim", DEFAULT_PUCK_SETTINGS["rim"])),
                lls=int(pdata.get("lls", DEFAULT_PUCK_SETTINGS["lls"])),
            )

        for idx, (vid, vdata) in enumerate((stored.get("vents") or {}).items(), start=1):
            if not isinstance(vdata, dict):
                continue
            self.vents[vid] = VentState(
                device_id=vid,
                dsi=vdata.get("dsi") or _new_dsi(),
                target_pop=vdata.get("target_pop"),
                led_pattern=int(vdata.get("led_pattern") or ((idx - 1) % 8) + 1),
                mve=vdata.get("mve"),
            )

        _LOGGER.debug(
            "Loaded %d persisted pucks and %d persisted vents",
            len(self.pucks),
            len(self.vents),
        )

    async def async_save_storage(self) -> None:
        """Persist current known devices and commanded targets."""
        data = {
            "pucks": {pid: p.to_persist_dict() for pid, p in self.pucks.items()},
            "vents": {vid: v.to_persist_dict() for vid, v in self.vents.items()},
        }
        await self._store.async_save(data)

    async def async_start(self) -> None:
        """Load persisted state and start the HTTP server."""
        await self.async_load_storage()
        await self.server.async_start()

    async def async_stop(self) -> None:
        """Stop the HTTP server and flush persisted state."""
        await self.server.async_stop()
        await self.async_save_storage()

    def _ensure_puck(self, puck_id: str) -> tuple[PuckState, bool]:
        if puck_id in self.pucks:
            return self.pucks[puck_id], False
        puck = PuckState(device_id=puck_id)
        self.pucks[puck_id] = puck
        _LOGGER.info("Discovered new Flair Puck: %s", puck_id)
        return puck, True

    def _ensure_vent(self, vent_id: str) -> tuple[VentState, bool]:
        if vent_id in self.vents:
            return self.vents[vent_id], False
        pattern = (len(self.vents) % 8) + 1
        vent = VentState(device_id=vent_id, led_pattern=pattern)
        self.vents[vent_id] = vent
        _LOGGER.info("Discovered new Flair Smart Vent: %s", vent_id)
        return vent, True

    async def async_handle_system_state(
        self,
        puck_uuids: list[str],
        vent_uuids: list[str],
        remote_ip: str | None = None,
    ) -> dict[str, Any]:
        """Process POST /puck-api/system-state and build response JSON."""
        now = _utc_now()
        new_pucks: list[str] = []
        new_vents: list[str] = []

        for pid in puck_uuids:
            puck, created = self._ensure_puck(pid)
            puck.last_seen = now
            if remote_ip:
                puck.remote_ip = remote_ip
            if created:
                new_pucks.append(pid)

        for vid in vent_uuids:
            vent, created = self._ensure_vent(vid)
            vent.last_seen = now
            if created:
                new_vents.append(vid)

        if new_pucks or new_vents:
            await self.async_save_storage()
            for pid in new_pucks:
                async_dispatcher_send(self.hass, f"{SIGNAL_NEW_PUCK}_{self.entry.entry_id}", pid)
            for vid in new_vents:
                async_dispatcher_send(self.hass, f"{SIGNAL_NEW_VENT}_{self.entry.entry_id}", vid)

        setup_mode = self.any_setup_mode
        pucks_out = [self.pucks[pid].to_system_state(self.gwt) for pid in puck_uuids if pid in self.pucks]
        vents_out = []
        for vid in vent_uuids:
            if vid in self.vents:
                v_state = self.vents[vid].to_system_state(setup_mode=setup_mode)
                if v_state is not None:
                    vents_out.append(v_state)

        self._notify_listeners()
        return {"pucks": pucks_out, "vents": vents_out, "bridges": []}

    async def async_handle_sensor_readings(
        self,
        puck_statuses: list[dict[str, Any]],
        vent_statuses: list[dict[str, Any]],
        remote_ip: str | None = None,
    ) -> None:
        """Process POST /puck-api/sensor-readings telemetry."""
        now = _utc_now()
        new_pucks: list[str] = []
        new_vents: list[str] = []
        dirty_storage = False

        for ps in puck_statuses:
            pid = ps.get("id")
            if not pid:
                continue
            puck, created = self._ensure_puck(pid)
            puck.last_seen = now
            if remote_ip:
                puck.remote_ip = remote_ip
            puck.tem = ps.get("tem")
            puck.dit = ps.get("dit")
            puck.dte = ps.get("dte")
            puck.pre = ps.get("pre")
            puck.hum = ps.get("hum")
            puck.lig = ps.get("lig")
            puck.rss = ps.get("rss")
            puck.svo = ps.get("svo")
            puck.fvs = ps.get("fvs")
            puck.fvw = ps.get("fvw")
            puck.fvb = ps.get("fvb")
            puck.mve = ps.get("mve")
            puck.iap = ps.get("iap")
            if puck.dte is not None:
                puck.dtc = int(puck.dte)
                puck.dtf = int(round((puck.dte / 100.0 * 9.0 / 5.0 + 32.0) * 100.0))
            if created:
                new_pucks.append(pid)
                dirty_storage = True

        for vs in vent_statuses:
            vid = vs.get("id")
            if not vid:
                continue
            vent, created = self._ensure_vent(vid)
            vent.last_seen = now
            vent.pop = vs.get("pop")
            vent.tem = vs.get("tem")
            vent.pre = vs.get("pre")
            vent.rss = vs.get("rss")
            vent.svo = vs.get("svo")
            vent.mrt = vs.get("mrt")
            vent.moc = vs.get("moc")
            vent.fvs = vs.get("fvs")
            vent.lst = vs.get("lst")
            if vs.get("mve") is not None and vent.mve != vs.get("mve"):
                vent.mve = vs.get("mve")
                dirty_storage = True
            # Seed target_pop from the vent's real position on first sight so we never
            # unexpectedly move an already-positioned vent.
            if vent.target_pop is None and vent.pop is not None:
                vent.target_pop = int(vent.pop)
                dirty_storage = True
            if created:
                new_vents.append(vid)
                dirty_storage = True

        if dirty_storage:
            await self.async_save_storage()
        for pid in new_pucks:
            async_dispatcher_send(self.hass, f"{SIGNAL_NEW_PUCK}_{self.entry.entry_id}", pid)
        for vid in new_vents:
            async_dispatcher_send(self.hass, f"{SIGNAL_NEW_VENT}_{self.entry.entry_id}", vid)

        self._notify_listeners()

    # ------------------------------------------------------------------
    # Commands invoked by Home Assistant entities
    # ------------------------------------------------------------------

    async def async_set_vent_position(self, vent_id: str, position: int) -> None:
        """Set desired percent-open (0-100) for a vent."""
        vent = self.vents.get(vent_id)
        if vent is None:
            return
        clamped = max(0, min(100, int(round(position))))
        vent.target_pop = clamped
        vent.dsi = _new_dsi()
        await self.async_save_storage()
        self._notify_listeners()

    async def async_set_vent_identify(self, vent_id: str, enabled: bool) -> None:
        """Toggle a vent's LED identification pattern (lst)."""
        vent = self.vents.get(vent_id)
        if vent is None:
            return
        vent.identify_led = enabled
        vent.dsi = _new_dsi()
        self._notify_listeners()

    async def async_set_puck_setup_mode(self, puck_id: str, enabled: bool) -> None:
        """Toggle 915 MHz RF vent pairing (Setup Mode / smo) on a Puck."""
        puck = self.pucks.get(puck_id)
        if puck is None:
            return
        puck.smo = enabled
        puck.dsi = _new_dsi()
        for vent in self.vents.values():
            vent.dsi = _new_dsi()
        await self.async_save_storage()
        self._notify_listeners()

    async def async_set_puck_setting(self, puck_id: str, key: str, value: Any) -> None:
        """Update a Puck display/config setting."""
        puck = self.pucks.get(puck_id)
        if puck is None or not hasattr(puck, key):
            return
        setattr(puck, key, value)
        puck.dsi = _new_dsi()
        await self.async_save_storage()
        self._notify_listeners()


FlairLocalConfigEntry = ConfigEntry[FlairLocalHub]

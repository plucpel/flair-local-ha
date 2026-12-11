"""Constants for the Flair Local integration."""

from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "flair_local"

CONF_PORT = "port"
CONF_GWT = "gwt"

DEFAULT_PORT = 8088
DEFAULT_GWT = "00000001"

STORAGE_VERSION = 1
STORAGE_KEY_PREFIX = f"{DOMAIN}_state"

# Devices are considered unavailable if no check-in has arrived within this window.
STALE_AFTER_SECONDS = 300

SIGNAL_NEW_PUCK = f"{DOMAIN}_new_puck"
SIGNAL_NEW_VENT = f"{DOMAIN}_new_vent"

PLATFORMS: list[Platform] = [
    Platform.COVER,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.SELECT,
    Platform.NUMBER,
]

# Default Puck state fields (all OTA fields pinned to 0 to prevent cloud firmware changes).
DEFAULT_PUCK_SETTINGS: dict[str, object] = {
    "tds": "C",       # Temperature display scale: "C" or "F"
    "pdc": "white",   # Puck display background: "white" or "black"
    "sbl": 50,        # Setpoint lower bound (F)
    "sbh": 90,        # Setpoint upper bound (F)
    "toc": 0,         # Temperature offset calibration (C * 100)
    "hcm": "a",       # Heat/cool mode: "a" (auto), "h" (heat), "c" (cool)
    "omo": "m",       # Operating mode: "m" (manual), "a" (auto)
    "spl": "u",       # Setpoint lock: "u" (unlocked), "l" (locked)
    "dtc": 2100,      # Display temp C * 100
    "dtf": 6980,      # Display temp F * 100
    "rim": 64,        # Reporting interval mode
    "lls": 1,         # Light/LED state
    "smo": False,     # Setup mode (915 MHz RF vent pairing)
}

TEMPERATURE_SCALES = ["C", "F"]
DISPLAY_COLORS = ["white", "black"]

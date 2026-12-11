# Flair Local for Home Assistant

100% local, cloud-free Home Assistant custom integration for **Flair Smart Vents** and **Flair Gateway Pucks** — no Flair cloud, no OAuth developer keys, and no extra RF/SDR hardware required.

## How It Works

During Wi-Fi setup (`Flair Wifi xxxx` SoftAP at `http://192.168.4.1`), a Flair Gateway Puck accepts custom `server` and `port` parameters via `POST /wifi/connect.cgi` and speaks plain HTTP directly to the configured server every ~25 seconds:

1. `POST /oauth/token` — exchanges `client_id` / `client_secret` for a local Bearer token
2. `POST /puck-api/system-state?version=7` — polls desired vent positions (`pop`), LED identification (`lst`), Puck display settings, and 915 MHz RF Vent Pairing Mode (`smo`)
3. `POST /puck-api/sensor-readings?version=7` — pushes live telemetry for the Gateway Puck and all paired Smart Vents

This integration embeds a lightweight `aiohttp` plain-HTTP server directly inside Home Assistant (default port `8088`), so your Gateway Puck talks straight to Home Assistant over your LAN while continuing to control all Smart Vents over its native 915 MHz sub-GHz radio.

## Features

- **Zero cloud dependence & zero external dependencies** (uses Home Assistant's built-in `aiohttp`).
- **Automatic device discovery** whenever a Gateway Puck or Smart Vent checks in.
- **Smart Vent Covers (`cover`):** `damper` device class supporting both standard cover services (`open_cover`, `close_cover`, `set_cover_position`) and tilt services (`open_cover_tilt`, `close_cover_tilt`, `set_cover_tilt_position`) for drop-in compatibility with existing automations.
- **Full Telemetry (`sensor`):**
  - *Smart Vents:* Duct Temperature (°C), Duct Pressure (kPa), Battery Voltage (V), RF RSSI (dBm), Motor Run Time (ms), Motor Current.
  - *Gateway Puck:* Temperature (°C), Internal Temperature, Humidity (%), Pressure (kPa), Ambient Light, Voltage (V), Wi-Fi RSSI (dBm).
- **100% Local Vent Pairing (`switch`):** Toggle **Vent Pairing Mode** (`smo`) on the Gateway Puck to pair brand-new Flair Smart Vents over 915 MHz RF without Flair's cloud.
- **Vent LED Identification (`switch`):** Toggle **Identify LED** (`lst`) on any vent to light up its LED bar and physically identify it.
- **Puck Display Controls (`select`, `number`):** Temperature scale (`C`/`F`), background color (`white`/`black`), temperature calibration (`toc`), and setpoint bounds (`sbl`/`sbh`).
- **Safe Restarts & OTA Lockout:** Persists known devices and vent targets in Home Assistant storage (never slams vents on restart), and pins all Puck OTA fields (`fas`, `faw`, `fab`, `fss`, `fsw`, `fsb`) to `0` so no unwanted firmware update is triggered.

---

## Installation (HACS)

1. Open **HACS → Integrations → ⋮ → Custom repositories**.
2. Add `https://github.com/plucpel/flair-local-ha` with category **Integration**.
3. Search for **Flair Local**, install it, and **restart Home Assistant**.
4. Go to **Settings → Devices & Services → + Add Integration → Flair Local**.
5. Configure:
   - **Listen Port:** `8088` (default)
   - **Gateway RF Network ID (`gwt`):** Optional 8-digit hex/zero-padded structure ID (e.g. `00000001`, or your existing Flair structure ID zero-padded to 8 digits if preserving an existing RF network ID).
6. Verify the local server is listening by opening `http://<HA-IP>:8088/health`.

---

## Provisioning Your Gateway Puck to Home Assistant

1. Put your Flair Gateway Puck into Wi-Fi setup mode so it broadcasts `Flair Wifi xxxx`.
2. Connect your computer (or a USB-connected Android phone with `adb`) to `Flair Wifi xxxx`.
3. Run [`tools/provision_flair_puck.sh`](tools/provision_flair_puck.sh):
   ```bash
   # Direct from a computer joined to Flair Wifi xxxx:
   ./tools/provision_flair_puck.sh <HA-IP> 8088

   # Or via a USB-connected Android phone joined to Flair Wifi xxxx (keeps your computer online):
   ./tools/provision_flair_puck.sh <HA-IP> 8088 --via-adb
   ```
4. Wait ~30–60 seconds for the Puck to join your 2.4 GHz Wi-Fi. Your Gateway Puck and all paired Smart Vents will automatically appear as devices under **Settings → Devices & Services → Flair Local**.

> **Note:** To revert a Puck back to Flair's cloud at any time, simply put it back into Wi-Fi setup mode and run standard Wi-Fi setup in the Flair app.

---

## Adding New Vents Later (100% Local)

1. Turn ON the **Vent Pairing Mode** switch on your Gateway Puck device in Home Assistant.
2. Insert batteries into the new Smart Vent near the Gateway Puck.
3. Wait ~1–3 minutes—once paired over 915 MHz RF, the new vent will automatically appear in Home Assistant.
4. Turn OFF **Vent Pairing Mode**, and optionally toggle **Identify LED** on the new vent to confirm its physical location.

---

## Running Tests

```bash
python3 tests/test_flair_local.py
```

## Disclaimer

This project is an independent, community-developed local integration and is not affiliated with, endorsed by, or supported by Flair (Standard Euler, Inc.).

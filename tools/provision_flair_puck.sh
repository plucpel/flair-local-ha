#!/usr/bin/env bash
# Provision a Flair Gateway Puck in SoftAP mode (Flair Wifi xxxx / 192.168.4.1)
# to connect to a local Home Assistant Flair Local server instead of Flair's cloud.
#
# Usage:
#   ./tools/provision_flair_puck.sh <HA_IP> [PORT] [--via-adb]
#
# Example (using Android phone connected via USB and joined to Flair Wifi xxxx):
#   ./tools/provision_flair_puck.sh 192.168.1.100 8088 --via-adb
#
# Example (when this computer itself is joined to Flair Wifi xxxx):
#   ./tools/provision_flair_puck.sh 192.168.1.100 8088
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "Usage: $0 <HA_IP> [PORT=8088] [--via-adb]"
  exit 1
fi

HA_IP="$1"
PORT="${2:-8088}"
MODE="${3:-direct}"
SERVER_URL="http://${HA_IP}"

echo "Provisioning Flair Gateway Puck at http://192.168.4.1/wifi/connect.cgi"
echo "  Target server : ${SERVER_URL}"
echo "  Target port   : ${PORT}"
echo "  Transport     : ${MODE}"
echo ""
read -r -p "Home 2.4GHz WiFi SSID: " SSID
read -r -s -p "Home 2.4GHz WiFi Password: " PASS
echo ""

BODY=$(python3 -c '
import urllib.parse, sys
print(urllib.parse.urlencode({
    "essid": sys.argv[1],
    "passwd": sys.argv[2],
    "client_id": "flair-local",
    "client_secret": "flair-local",
    "server": sys.argv[3],
    "port": sys.argv[4],
    "return_url": "https://example.com",
}))
' "$SSID" "$PASS" "$SERVER_URL" "$PORT")

if [ "$MODE" = "--via-adb" ]; then
  echo "Sending POST via connected Android device (adb over wlan0)..."
  adb shell "curl --interface wlan0 -sS -i --max-time 10 -X POST -H 'Content-Type: application/x-www-form-urlencoded;charset=UTF-8' --data '$BODY' http://192.168.4.1/wifi/connect.cgi"
else
  echo "Sending POST directly from this machine..."
  curl -sS -i --max-time 10 -X POST \
    -H "Content-Type: application/x-www-form-urlencoded;charset=UTF-8" \
    --data "$BODY" \
    "http://192.168.4.1/wifi/connect.cgi"
fi

echo ""
echo "Done! Wait ~30-60s for the Puck to join Wi-Fi and check in to Home Assistant."

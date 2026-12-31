#!/usr/bin/env python3
"""
rs_mqtt_agent.py -- expose Raysharp floodlights & sirens to Home Assistant via MQTT.

Publishes Home Assistant MQTT Discovery configs so each camera auto-appears in HA as:
  * a light entity  (on/off + brightness 1..100)   switch.<cam>_floodlight / light.<cam>_floodlight
  * a switch entity (siren on/off)                  switch.<cam>_siren
It then bridges MQTT commands <-> the 9988 protocol using the `ipc9988` library, and
publishes state back. Once running, HA treats the floodlight/siren as normal devices:
dashboard toggle buttons, motion automations, time schedules -- all handled in HA.

Requires: the ipc9988 package installed with the mqtt extra:  pip install .[mqtt]  Run it where the cameras
are reachable (e.g. the Frigate host). Keep alive via systemd / docker / tmux.
"""
import json, time, threading, logging, sys
import paho.mqtt.client as mqtt
from ipc9988 import Camera

# ================= CONFIG =================
MQTT_HOST = "127.0.0.1"
MQTT_PORT = 1883
MQTT_USER = None
MQTT_PASS = None
DISCOVERY_PREFIX = "homeassistant"   # HA default
NODE = "ipc9988"

CAM_USER = "admin"
CAM_PASS = "your-camera-password"
CAMERAS = {
    "front_door": "192.168.30.150",
    # "driveway": "192.168.30.151", ...
}
DEFAULT_BRIGHTNESS = 80
# ==========================================

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("rs-agent")

AVAIL = "%s/status" % NODE
_bri = {name: DEFAULT_BRIGHTNESS for name in CAMERAS}     # desired brightness per cam
_lock = threading.Lock()

def t_light_cmd(n):  return "%s/%s/floodlight/set" % (NODE, n)
def t_light_st(n):   return "%s/%s/floodlight/state" % (NODE, n)
def t_bri_cmd(n):    return "%s/%s/floodlight/bri/set" % (NODE, n)
def t_bri_st(n):     return "%s/%s/floodlight/bri" % (NODE, n)
def t_siren_cmd(n):  return "%s/%s/siren/set" % (NODE, n)
def t_siren_st(n):   return "%s/%s/siren/state" % (NODE, n)

def _device(n):
    return {"identifiers": ["%s_%s" % (NODE, n)], "name": "%s camera" % n,
            "manufacturer": "Raysharp/Swann", "model": "NHD-865"}

def publish_discovery(client):
    for n in CAMERAS:
        light = {
            "name": "Floodlight", "unique_id": "%s_%s_floodlight" % (NODE, n),
            "object_id": "%s_floodlight" % n,   # -> entity_id light.<cam>_floodlight
            "schema": "basic",
            "command_topic": t_light_cmd(n), "state_topic": t_light_st(n),
            "payload_on": "ON", "payload_off": "OFF",
            "brightness_command_topic": t_bri_cmd(n), "brightness_state_topic": t_bri_st(n),
            "brightness_scale": 100, "on_command_type": "first",
            "availability_topic": AVAIL, "device": _device(n),
        }
        siren = {
            "name": "Siren", "unique_id": "%s_%s_siren" % (NODE, n),
            "object_id": "%s_siren" % n,        # -> entity_id switch.<cam>_siren
            "command_topic": t_siren_cmd(n), "state_topic": t_siren_st(n),
            "payload_on": "ON", "payload_off": "OFF", "icon": "mdi:alarm-light",
            "availability_topic": AVAIL, "device": _device(n),
        }
        client.publish("%s/light/%s_%s_floodlight/config" % (DISCOVERY_PREFIX, NODE, n),
                       json.dumps(light), retain=True)
        client.publish("%s/switch/%s_%s_siren/config" % (DISCOVERY_PREFIX, NODE, n),
                       json.dumps(siren), retain=True)
    log.info("published discovery for %d cameras", len(CAMERAS))

def refresh_state(client, n):
    try:
        s = Camera(CAMERAS[n], CAM_USER, CAM_PASS).status()
        client.publish(t_light_st(n), "ON" if s["light"] else "OFF", retain=True)
        client.publish(t_bri_st(n), str(s["brightness"]), retain=True)
        client.publish(t_siren_st(n), "ON" if s["siren"] else "OFF", retain=True)
    except Exception as e:
        log.warning("%s state refresh failed: %s", n, e)

def handle(client, n, kind, payload):
    cam = Camera(CAMERAS[n], CAM_USER, CAM_PASS)
    try:
        if kind == "light":
            if payload == "ON":
                with _lock: b = _bri[n]
                cam.light_on(b); client.publish(t_light_st(n), "ON", retain=True)
            else:
                cam.light_off(); client.publish(t_light_st(n), "OFF", retain=True)
        elif kind == "bri":
            b = max(1, min(100, int(payload)))
            with _lock: _bri[n] = b
            cam.light_on(b)  # setting brightness implies/keeps on (HA light semantics)
            client.publish(t_bri_st(n), str(b), retain=True)
            client.publish(t_light_st(n), "ON", retain=True)
        elif kind == "siren":
            if payload == "ON":
                cam.siren_on(); client.publish(t_siren_st(n), "ON", retain=True)
            else:
                cam.siren_off(); client.publish(t_siren_st(n), "OFF", retain=True)
        log.info("%s %s <- %s", n, kind, payload)
    except Exception as e:
        log.warning("%s %s cmd failed: %s", n, kind, e)

def on_connect(client, u, flags, rc, *a):
    log.info("MQTT connected rc=%s", rc)
    client.publish(AVAIL, "online", retain=True)
    publish_discovery(client)
    for n in CAMERAS:
        client.subscribe(t_light_cmd(n)); client.subscribe(t_bri_cmd(n)); client.subscribe(t_siren_cmd(n))
        threading.Thread(target=refresh_state, args=(client, n), daemon=True).start()

def on_message(client, u, msg):
    p = msg.payload.decode(errors="replace").strip()
    for n in CAMERAS:
        if msg.topic == t_light_cmd(n):  return _spawn(client, n, "light", p)
        if msg.topic == t_bri_cmd(n):    return _spawn(client, n, "bri", p)
        if msg.topic == t_siren_cmd(n):  return _spawn(client, n, "siren", p)

def _spawn(client, n, kind, payload):
    threading.Thread(target=handle, args=(client, n, kind, payload), daemon=True).start()

def main():
    client = mqtt.Client()
    if MQTT_USER:
        client.username_pw_set(MQTT_USER, MQTT_PASS)
    client.will_set(AVAIL, "offline", retain=True)
    client.on_connect = on_connect
    client.on_message = on_message
    while True:
        try:
            client.connect(MQTT_HOST, MQTT_PORT, 60)
            client.loop_forever()
        except Exception as e:
            log.warning("mqtt error: %s; retry in 5s", e)
            time.sleep(5)

if __name__ == "__main__":
    main()

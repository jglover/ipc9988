#!/usr/bin/env python3
"""
frigate_light_bridge.py -- turn Raysharp floodlights on when Frigate detects something.

Subscribes to Frigate's MQTT event stream and, when a trigger object (default: person) is
detected on a mapped camera, switches that camera's floodlight ON via the ipc9988 library,
then OFF after a quiet period. This gives object-aware, day/night-independent triggering
that the camera's own PIR linkage (night-gated) can't.

Requires: the ipc9988 package installed with the mqtt extra:  pip install .[mqtt]

Edit the CONFIG block, then run:  python3 frigate_light_bridge.py
(Keep it running: a systemd unit, a tmux session, or a tiny Docker sidecar all work.)
"""
import json, time, threading, logging, sys
import paho.mqtt.client as mqtt
from ipc9988 import Camera

# ================= CONFIG =================
MQTT_HOST = "127.0.0.1"
MQTT_PORT = 1883
MQTT_USER = None            # or "user"
MQTT_PASS = None            # or "pass"
MQTT_TOPIC = "frigate/events"

CAM_USER = "admin"
CAM_PASS = "your-camera-password"
# Frigate camera name (as in frigate config)  ->  camera IP
CAMERAS = {
    "front_door": "192.168.30.150",
    # "driveway":  "192.168.30.151",
    # ... add all 8
}

TRIGGER_LABELS = {"person"}   # objects that turn the light on ({"person","car"} etc.)
LIGHT_SECONDS  = 60           # keep light on this long after the last detection
BRIGHTNESS     = 80           # 1..100
SIREN_ON_TRIGGER = False      # also sound the siren on trigger (loud!)

NIGHT_ONLY = False            # True => only act between NIGHT_START and NIGHT_END (local time)
NIGHT_START_H = 18
NIGHT_END_H   = 6
# ==========================================

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("bridge")

_timers = {}      # cam_ip -> threading.Timer
_is_on  = {}      # cam_ip -> bool
_lock = threading.Lock()

def _night_ok():
    if not NIGHT_ONLY:
        return True
    h = time.localtime().tm_hour
    if NIGHT_START_H <= NIGHT_END_H:
        return NIGHT_START_H <= h < NIGHT_END_H
    return h >= NIGHT_START_H or h < NIGHT_END_H   # wraps midnight

def _light(ip, on):
    try:
        cam = Camera(ip, CAM_USER, CAM_PASS)
        if on:
            cam.light_on(BRIGHTNESS)
            if SIREN_ON_TRIGGER:
                cam.siren_on()
        else:
            cam.light_off()
            if SIREN_ON_TRIGGER:
                cam.siren_off()
        log.info("%s light %s", ip, "ON" if on else "OFF")
    except Exception as e:
        log.warning("%s light %s failed: %s", ip, "ON" if on else "OFF", e)

def _off_later(ip):
    with _lock:
        _is_on[ip] = False
    _light(ip, False)

def trigger(ip):
    if not _night_ok():
        return
    with _lock:
        t = _timers.get(ip)
        if t:
            t.cancel()
        if not _is_on.get(ip):
            _is_on[ip] = True
            threading.Thread(target=_light, args=(ip, True), daemon=True).start()
        nt = threading.Timer(LIGHT_SECONDS, _off_later, args=(ip,))
        nt.daemon = True
        _timers[ip] = nt
        nt.start()

def on_connect(c, u, flags, rc, *a):
    log.info("connected to MQTT rc=%s; subscribing %s", rc, MQTT_TOPIC)
    c.subscribe(MQTT_TOPIC)

def on_message(c, u, msg):
    try:
        ev = json.loads(msg.payload.decode())
    except Exception:
        return
    after = ev.get("after") or ev.get("before") or {}
    cam_name = after.get("camera")
    label = after.get("label")
    ip = CAMERAS.get(cam_name)
    if ip and label in TRIGGER_LABELS and ev.get("type") in ("new", "update"):
        log.info("event: %s on %s (type=%s) -> trigger %s", label, cam_name, ev.get("type"), ip)
        trigger(ip)

def main():
    client = mqtt.Client()
    if MQTT_USER:
        client.username_pw_set(MQTT_USER, MQTT_PASS)
    client.on_connect = on_connect
    client.on_message = on_message
    while True:
        try:
            client.connect(MQTT_HOST, MQTT_PORT, 60)
            client.loop_forever()
        except Exception as e:
            log.warning("mqtt loop error: %s; retrying in 5s", e)
            time.sleep(5)

if __name__ == "__main__":
    main()

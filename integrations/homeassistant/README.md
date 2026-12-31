# Home Assistant integration: floodlight and siren

`rs_mqtt_agent.py` exposes every camera's **floodlight** (light + brightness) and **siren**
(switch) to Home Assistant as native MQTT entities (auto-discovered). HA then owns all the
logic (dashboard buttons, motion automations, time schedules), and the agent just executes.

## 1. Run the agent
On a host that can reach the cameras (e.g. the Frigate box), with ipc9988 installed (`pip install .[mqtt]` from the repo root):
```
# edit CONFIG in rs_mqtt_agent.py: MQTT_HOST/creds (same broker HA & Frigate use), CAMERAS map
python3 rs_mqtt_agent.py
```
Keep it alive with systemd/docker/tmux. It publishes HA MQTT Discovery, so in HA you'll get:
- `light.<cam>_floodlight`  (on/off + brightness)
- `switch.<cam>_siren`

(Requires the MQTT integration in HA pointed at the same broker. Check **Settings → Devices →
"<cam> camera"** to confirm the entities appeared.)

## 2. Dashboard buttons (manual control)
```yaml
type: horizontal-stack
cards:
  - type: button
    entity: light.front_door_floodlight
    name: Floodlight
    icon: mdi:light-flood-down
  - type: button
    entity: switch.front_door_siren
    name: Siren
    icon: mdi:alarm-light
```

## 3. Motion-triggered light (Frigate person -> floodlight, auto-off)
First add a timer helper (Settings → Devices & services → Helpers → Timer) named
`front_door_light` (or create via YAML: `timer: front_door_light:` ).

```yaml
automation:
  - alias: "Frontdoor person -> floodlight on"
    trigger:
      - platform: mqtt
        topic: frigate/events
    condition:
      - condition: template
        value_template: >
          {{ trigger.payload_json.type in ['new','update']
             and trigger.payload_json.after.camera == 'front_door'
             and trigger.payload_json.after.label == 'person' }}
    action:
      - service: light.turn_on
        target: { entity_id: light.front_door_floodlight }
        data: { brightness_pct: 80 }
      - service: timer.start
        target: { entity_id: timer.front_door_light }
        data: { duration: "00:01:00" }   # keep on 60s after last person

  - alias: "Frontdoor floodlight timer -> off"
    trigger:
      - platform: event
        event_type: timer.finished
        event_data: { entity_id: timer.front_door_light }
    action:
      - service: light.turn_off
        target: { entity_id: light.front_door_floodlight }
```

## 4. Time-based (e.g. floodlight motion only after dark; siren only 22:00–06:00)
Add a condition to the motion automation:
```yaml
    condition:
      - condition: template     # (the person-check from above)
        value_template: >
          {{ trigger.payload_json.type in ['new','update']
             and trigger.payload_json.after.camera == 'front_door'
             and trigger.payload_json.after.label == 'person' }}
      - condition: sun          # only between sunset and sunrise
        after: sunset
        before: sunrise
```
Or a Schedule helper (Settings → Helpers → Schedule) used as a condition:
`- condition: state`  `entity_id: schedule.floodlight_hours`  `state: "on"`.

A standalone "sound siren 22:00–06:00 on person" automation is the same pattern with a
`switch.turn_on`/`switch.turn_off` on `switch.front_door_siren` and a time/sun condition.

## Notes
- Scale to all 8 cameras: add them to `CAMERAS` in the agent; HA auto-creates each pair.
  Duplicate the automations per camera (or make a single automation that maps
  `trigger.payload_json.after.camera` -> the matching `light.<cam>_floodlight`).
- The agent publishes `ipc9988/status` online/offline (LWT), so HA marks entities unavailable
  if the agent stops.

# ipc9988

[![PyPI](https://img.shields.io/pypi/v/ipc9988)](https://pypi.org/project/ipc9988/)
[![Python versions](https://img.shields.io/pypi/pyversions/ipc9988)](https://pypi.org/project/ipc9988/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

A small Python library and command-line tool for controlling IP cameras that speak the
RaySharp "9988" private protocol. It works with cameras such as the Swann NHD-865 and other
RaySharp OEM spotlight and bullet models, driving them directly over the network with no NVR
required. It covers the floodlight, siren, password, network settings, reboot, factory reset,
and LAN discovery.

By default these cameras require Swann's NVR and mobile app, which keep the floodlight, siren,
and even the camera's own configuration behind proprietary hardware and a cloud account.
ipc9988 controls the camera directly over the local network, with no NVR, app, or cloud account.
It provides the functions the NVR and app expose and adds more: Home Assistant entities,
Frigate-triggered lighting, and scripted changes to passwords, IP settings, and configuration
across multiple cameras.

It is designed for easy integration with Home Assistant: an included MQTT agent exposes each
camera's floodlight and siren as native HA entities via MQTT discovery, so they drop straight
into dashboards and automations. A Frigate bridge is also included, to switch the lights on
from Frigate's object-detection events. See [Usage with Home Assistant](#usage-with-home-assistant).

It was developed and tested against a **Swann NHD-865F** (a RaySharp OEM camera on a
Sigmastar SoC). The same protocol is used across a large range of RaySharp-built cameras
sold under many brands, so other models are likely to work (see [Compatibility](#compatibility)).

The name refers to the protocol's TCP port (9988). This project is independent and is not
affiliated with or endorsed by any camera vendor; brand and model names are used only to
describe hardware it is known or expected to work with.

## Install

```sh
pip install ipc9988      # from PyPI
pip install .            # from a local checkout: library + CLI
pip install .[mqtt]      # also installs paho-mqtt, for the integrations
pip install -e .[dev]    # editable, with pytest
```

Python 3.7+. No required runtime dependencies.

## Quick start

```python
from ipc9988 import Camera

cam = Camera("192.168.30.150", "admin", "PASSWORD")

cam.light_on(brightness=80)        # floodlight on (manual override; works day or night)
cam.light_off()
cam.siren_on(volume=10)
cam.siren_off()
cam.status()                       # {'light': bool, 'brightness': int, 'siren': bool, 'volume': int}

cam.set_password("newpass")        # returns True once a re-login with the new password succeeds
cam.net_info()                     # current ip / mask / gateway / dns / mode
cam.set_static_ip("192.168.30.150", "255.255.255.0", "192.168.30.1")
cam.set_dhcp()

cam.reboot()
cam.defaults()                     # factory-default network + admin password
cam.factory_reset(scope="settings")
```

## Command line

The package installs two commands.

`ipc9988` operates on a single camera:

```
ipc9988 HOST USER PWD <command> [args]

  status
  light on [brightness] | light off
  siren on [volume]     | siren off
  passwd NEWPWD [user]
  net
  static IP MASK GW [modebyte]
  dhcp
  schedule show | allon | alloff
  schedule set|arm|disarm DAYS HH:MM HH:MM   # floodlight motion-arming schedule
  schedule clear DAYS
  siren-schedule show|allon|alloff|set|arm|disarm|clear ...   # same, for the siren
  defaults
  reboot
  factory-reset settings | full
  read PAGE
  set  PAGE OFF VAL
```

`schedule` controls the floodlight's weekly plan: a set slot means the floodlight is armed to
respond to motion during that half hour, not that the light is forced on. The grid is 7 days of
48 half-hour slots (day 0 = Sunday); `schedule show` prints an hour ruler. The siren has its own
identical schedule on page 861: `siren-schedule` takes the same subcommands. The siren grid's
layout is mirrored from the floodlight and matches the partial page-861 dump we have; run
`siren-schedule show` (read-only) to confirm it looks right before relying on siren writes.

`ipc9988-discover` finds cameras on the local network and can act on all of them at once:

```
ipc9988-discover [--cidr 192.168.30.0/24] [--user admin] [--pass PASSWORD]
ipc9988-discover --reboot [--yes]
ipc9988-discover --factory-reset [--yes]
```

With no `--cidr`, the host's own /24 is scanned. It lists every host with port 9988 open and
whether a login succeeded. `--reboot` and `--factory-reset` act on the cameras that logged in,
and prompt for confirmation unless `--yes` is given.

## Usage with Home Assistant

The `integrations/homeassistant/` agent (`mqtt_agent.py`) bridges the cameras to Home
Assistant over MQTT. It uses MQTT discovery, so each camera shows up as native HA entities
with no YAML wiring: a `light` (on/off + brightness) and a `switch` (siren). From there the
dashboard buttons, motion automations, and time schedules are ordinary Home Assistant.

```
cameras (9988) --- mqtt_agent.py --- MQTT broker --- Home Assistant
                   (runs where the cameras are reachable)
```

1. Install with the MQTT extra on a host that can reach the cameras (e.g. the Frigate box):

   ```sh
   pip install .[mqtt]
   ```

2. Edit the `CONFIG` block in `mqtt_agent.py` (the MQTT broker, which is the same one HA uses;
   the camera credentials; and the `CAMERAS` map of name to IP), then run it and keep it alive
   (systemd, a container, or tmux):

   ```sh
   python3 integrations/homeassistant/mqtt_agent.py
   ```

3. In Home Assistant (with the MQTT integration pointed at the same broker), each camera appears
   under **Settings → Devices** as:

   - `light.<name>_floodlight`: on/off and brightness
   - `switch.<name>_siren`: siren on/off

Put those entities on a dashboard for manual control, trigger them from a Frigate MQTT event for
motion-activated lighting, or gate them with a `sun`/schedule condition for time-of-day behaviour.
`integrations/homeassistant/README.md` has ready-to-paste automations for each of those.

For a setup without Home Assistant, `integrations/frigate/frigate_light_bridge.py` does
motion-to-light directly from Frigate's MQTT events.

## Compatibility

Only the Swann NHD-865F has been tested. Everything else in this table is **untested** and
listed by how likely it is to work, based on sharing the RaySharp firmware generation that
exposes the 9988 protocol. A unit is compatible in practice if it listens on TCP 9988 and
accepts the binary login this library uses; the quickest check is to run `ipc9988-discover`
and then `ipc9988 <ip> admin <pass> status`.

Note that several of the brands below ship a mix of OEMs (RaySharp, Dahua, Hikvision, …) across
their ranges. Only the RaySharp-based, 9988-protocol units apply; the brand name alone does not
guarantee a match.

| Vendor | Model(s) | Why it's listed | Tested |
|---|---|---|---|
| Swann | NHD-865F | Development/reference device, firmware V6.22.4.5 | **Yes** |
| Swann | NHD-865MSB, NHD-866MSD, NHD-875ER/WLB, NHD-876DER/MSD, NHD-877DWL, NHD-885MSB/MSD/MSFB, NHD-886MSD, NHD-887MSB/MSFB, NHD-888MSD | Same Swann NHD-8xx RaySharp spotlight/Master-Series family | No |
| Night Owl | RaySharp-based IP models | Known RaySharp OEM (also OEMs Hikvision) | No |
| Lorex | RaySharp-based IP models | Known RaySharp OEM (also OEMs Dahua) | No |
| Amcrest | RaySharp-based IP models | Known RaySharp OEM (also OEMs Dahua) | No |
| EverFocus | Vanguard series | Known RaySharp OEM | No |
| Revo | RaySharp-based IP models | Known RaySharp OEM | No |
| Zxtech / Xvision (UK) | RaySharp-based IP models | OUI/firmware trace to Zhuhai RaySharp | No |
| Partizan, Cobra, Floureon, other white-label | RaySharp-based spotlight/bullet IP cameras | Generic RaySharp OEM units | No |

If you confirm a model works (or doesn't), a note in an issue/PR to update this table is welcome.

## Reset and recovery

`factory-reset settings` resets the feature pages and leaves the network and password alone,
so the camera stays reachable. `factory-reset full` also resets the user table and network: the
camera reverts to its factory password and factory network mode, and may change IP.

Before a full reset (or a physical reset), read where it will land:

```sh
ipc9988 HOST USER PWD defaults
```

- If the default network mode is **dhcp**, the camera simply requests a new lease after the
  reset; find it again with `ipc9988-discover` or your DHCP server's lease table.
- If the default is a **static IP on another subnet**, add a matching address to your interface
  first, reconfigure over it, then remove it:

  ```sh
  ip addr add 192.168.1.2/24 dev eth0        # match the camera's default subnet
  ipc9988 192.168.1.<default> admin <default-pw> static 192.168.30.150 255.255.255.0 192.168.30.1
  ip addr del 192.168.1.2/24 dev eth0
  ```

A full reset is recoverable in software as long as the camera is reachable. A camera that is both
unreachable and not logged-in needs a physical reset (look for a reset button on the pigtail).
No software, including this tool, can reach it.

## Protocol support and limitations

This library implements the protocol as found on the NHD-865F generation:

- **Transport:** 16-byte framed messages on TCP 9988, with a "MODE 2" bit-permutation cipher
  applied to the header and body (the device rejects un-ciphered frames).
- **Login:** a binary username/password record. Authentication is per-connection.
- **Config:** typed "pages" read with QueryParam and written with SetParam; factory values via
  DefaultParam.

See `docs/PROTOCOL.md` for the cipher, login, and page/offset details.

### Newer firmware (SRP): not yet supported

Static analysis of a newer RaySharp build (an N4-series NVR, firmware V220418, 2022) shows the
9988 login replaced with an **SRP** (Secure Remote Password) handshake instead of the binary
login above; the MODE-2 transport cipher appears unchanged. Cameras on this newer firmware
generation are **not supported yet**.

Feasibility of adding it looks **moderate**. SRP itself is a standard algorithm; the work is
(1) recovering the exact SRP parameters (group, hash, verifier layout) and message sequence from
firmware, and (2) re-verifying the page/field offsets, which can differ between firmware
generations. This assessment is from firmware only; no live newer device was available to
confirm against.

## Project layout

```
src/ipc9988/     cipher, protocol, camera, discovery, const, exceptions, cli, cli_discover
integrations/    home assistant (MQTT discovery agent), frigate (motion-to-light bridge)
docs/PROTOCOL.md cipher, login, and page/offset reference
tests/           pytest suite
```

## Notes

- Changing a camera's password breaks any client still using the old one (e.g. Frigate) until
  that client is updated.
- After moving a camera to static, reserve or exclude its IP in your DHCP server.
- `set_static_ip` reconnects to the target IP to confirm the switch. Writing the camera's current
  IP keeps it reachable; a bad switch is recoverable by power-cycle or factory reset.

## AI disclosure and the role of vibe coding

I think disclosing AI use matters. The firmware is stripped and required protocol (framing,
cipher, login, and all the page and field offsets) reverse-engineering. Due to the lack of
symbols this required Ghidra and vtable work, the exact kind of slow decompilation and digging
work that AI is useful for. It also writes more concise Python than me, so it was used for some
of the coding and heavily reviewed and monitored. Everything here includes tests and was
verified on a Swann NHD-865F. Steered by a human with low level hardware and reverse engineering
experience.

## License

MIT. See `LICENSE`.

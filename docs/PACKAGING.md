# Packaging for Home Assistant and Frigate

There are two separate ways to distribute this for Home Assistant. They are different
mechanisms with different requirements and different reach. Frigate is a third case: it has
no plugin marketplace, so "integration" there means consuming its event stream.

## Repository layout: keep these separate

This library stays one repo. The HACS integration and the Supervisor add-on each need to be
their own repo, because:

- HACS allows only one integration per repository and expects the integration at
  `custom_components/<domain>/` from the repo root, which does not sit naturally alongside this
  project's `src/` package layout.
- A Supervisor add-on repository is an entirely different, Docker-based structure
  (`repository.yaml` plus one folder per add-on), unrelated to a Python package.

So the end state is three repos, with the two Home Assistant repos depending on this one:

    ipc9988          this library + CLI (published to PyPI)
    ipc9988-ha-hass     HACS custom integration; depends on ipc9988 via manifest requirements
    ipc9988-ha-addon    Supervisor add-on; Dockerfile pip-installs ipc9988 and runs the agent

Names are suggestions. The Frigate bridge is a single script and can stay in this repo's
`integrations/` or move into the add-on, as you prefer.

## Option A: custom integration (HACS)

A native Home Assistant integration that uses the `ipc9988` library to talk to cameras
directly and exposes them as entities. Works on every HA install type (OS, Supervised,
Container, Core) and is configured from the HA UI. This is the better long-term fit.

Repository requirements (HACS):
- Public GitHub repository.
- Integration code under `custom_components/<domain>/`; only one integration per repository.
- `manifest.json` in that directory with at least `domain`, `name`, `documentation`,
  `issue_tracker`, `codeowners`; plus `version` (semver) and, in practice, `config_flow`,
  `integration_type`, `iot_class`, and `requirements` (e.g. `"ipc9988==1.0.0"`).
- `hacs.json` at the repository root.
- `README.md`. A HACS validation GitHub Action is recommended.
- Listing in the default HACS store requires a submission to the hacs/default repo and brand
  assets in home-assistant/brands; until then, users add it as a custom repository by URL.

Code to write (not present yet):
- `config_flow.py` for UI setup (host, username, password; one entry per camera).
- `__init__.py` to set up a connection/coordinator.
- `light.py` for the floodlight (on/off + brightness, page 715).
- `switch.py` for the siren (page 715).
- Depend on `ipc9988` through the manifest `requirements`.
- Home Assistant runs on asyncio and the library uses blocking sockets, so calls must go
  through `hass.async_add_executor_job` (or the library needs an async variant).

## Option B: add-on (Supervisor app)

Package the existing MQTT agent (`integrations/homeassistant/mqtt_agent.py`) as a Supervisor
add-on: a Docker container installed from an add-on repository. It still publishes MQTT
discovery, so entities appear through the MQTT integration. Installs only on Home Assistant
OS and Supervised (the install types that have the Supervisor).

Add-on folder requirements:
- `config.yaml`: `name`, `version`, `slug`, `description`, `arch` (amd64/aarch64/...), plus
  `options` and `schema` (the cameras map and MQTT host/credentials) and host networking so
  the container can reach both the cameras and the broker.
- `Dockerfile`: `FROM ghcr.io/home-assistant/base:latest`, install Python and the library,
  run the agent. Since Supervisor 2026.04.0 the `BUILD_FROM` build arg is no longer provided
  by default, so set `FROM` explicitly.
- `run.sh` entrypoint.
- Optional: `icon.png` (128x128), `logo.png` (~250x100), `DOCS.md`, `README.md`,
  `CHANGELOG.md`, `apparmor.txt`, `translations/`.
- Distributed from an add-on repository (a GitHub repo with `repository.yaml` and one folder
  per add-on) that the user adds to the Supervisor store, or built and pushed to a registry.

This reuses the agent almost unchanged but is limited to Supervisor installs and still depends
on an MQTT broker.

## Recommendation

- Fast path: ship Option B (the add-on). Minimal new code, good for Home Assistant OS users.
- Proper path: Option A (the HACS integration). Native, all install types, UI configuration.
- The two can coexist, which is a common pattern.

## Frigate

Frigate has no third-party plugin or add-on marketplace. Integration with it is through its
MQTT event stream (topic `frigate/events`) and its HTTP API, not a plugin installed into
Frigate. For this project:

- Motion-triggered lighting lives in Home Assistant automations, or in the standalone
  `integrations/frigate/frigate_light_bridge.py`, driven by Frigate's MQTT events. Nothing is
  registered with Frigate itself.
- Requirements on the Frigate side are only that MQTT is enabled in Frigate's configuration
  and object detection is running on the relevant cameras.
- The official Frigate Home Assistant integration (blakeblackshear/frigate-hass-integration,
  itself a HACS integration) is optional and complementary; it provides Frigate's own camera
  entities and events, which the automations above can trigger on.
- The stable contract to build against is the `frigate/events` MQTT message schema.

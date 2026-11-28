# Miele Local - Home Assistant Integration

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)
[![IoT Class: Local Push](https://img.shields.io/badge/IoT_Class-Local_Push-orange.svg)](https://www.home-assistant.io/blog/2016/02/12/classifying-the-internet-of-things/)

Custom Home Assistant integration for connecting completely locally to your Miele@home appliances through **[Miele Local Server](https://github.com/ExcaliburDk/miele-local-server)** — with real-time Server-Sent Events (SSE) push updates and zero cloud dependency.

## Features

- **100% Local Push (`local_push`)**: Listens to `/events` via SSE for instant state updates, backed by configurable periodic REST polling.
- **Zero-Config Discovery**: Automatically discovers `miele-local` servers on your LAN via mDNS (`_http._tcp.local.`), or configure manually by IP and port (`5001`).
- **Clean Appliance Status**: Properly distinguishes active cycles from `Off` / `Off (Deep Sleep)` so stale program registers from finished washes are not shown as active remaining time.
- **Sensors per Appliance**:
  - `Status` (including deep-sleep awareness)
  - `Program` & `Phase` (active program/phase, with `last_program` attribute)
  - `Remaining Time` (`min`), `Finish Time` (`timestamp`), `Elapsed Time` (`min`), `Progress` (`%`)
  - `Spin Speed` (`rpm`), `Temperature` & `Target Temperature` (when supported)
  - Statistics & Energy Dashboard: `Total Runs`, `Energy Logged` (`kWh`, `total_increasing`), `Water Logged` (`L`, `total_increasing`)
  - Diagnostics: `Serial Number`, `XKM Module`, `Remote Control`
- **Binary Sensors per Appliance**:
  - `Running`, `Door`, `Info Alert`, `Failure`, `Communication Error` (diagnostic, reflects `last_error`), `Remote Start Ready`, `Deep Sleep`
- **Control Buttons**:
  - `Start`, `Pause`, `Stop`, `Wake Up`, `Refresh`
- **Translations**: English (`en`) and Danish (`da`).

## Prerequisites

You must have **[Miele Local Server](https://github.com/ExcaliburDk/miele-local-server)** running on your network (for example via Docker on QNAP NAS at `http://10.0.0.181:5001`).

## Installation via HACS

1. Open **HACS** → **Integrations** in Home Assistant.
2. Open the menu (**⋮**) → **Custom repositories**.
3. Add `https://github.com/ExcaliburDk/Miele-local-home-assistant` with category **Integration**.
4. Search for **Miele Local** and click **Download**, then restart Home Assistant.
5. Go to **Settings** → **Devices & Services** → **Add Integration** → **Miele Local** (or accept the discovered server notification).

## Attribution & License

Inspired by [ExcaliburDk/tado-local-homeassistant](https://github.com/ExcaliburDk/tado-local-homeassistant) and paired with [ExcaliburDk/miele-local-server](https://github.com/ExcaliburDk/miele-local-server).

Licensed under the **GNU General Public License v3.0 (GPL-3.0)**. See [LICENSE](LICENSE).

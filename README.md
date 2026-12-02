<p align="center"><strong>English</strong> · <a href="README.zh-CN.md">简体中文</a></p>

# Direct Power

A Decky Loader plugin for **ArmadaOS Freedom** (Lenovo Legion Y700 Gen4) that
combines two former side projects:

- **Battery care** — keeps the battery inside a charge window while you game,
  and charges fully on the desktop, with live power telemetry.
- **Screen flip** — one switch that flips the gamescope session upside down
  (180°) for mounts where the tablet sits the other way round.

The old `battery-care` and `decky-flip` plugins are superseded by this one.

## What the panel shows

Two sections, in this order: **旁路供电** (bypass power) and **屏幕方向** (screen
orientation). The first one is the old battery-care panel — the name now says what
the 55 / 70 / 80 % window actually does on this tablet: it keeps the tablet on the
USB-C input instead of cycling the battery.

| Row | Meaning |
| --- | --- |
| 充电策略 / 直充阈值 | `auto`, `limit` or `full`, plus 55 / 70 / 80 % charge window |
| 当前生效 | what the EC is actually asked to do right now |
| 供电 | charging / straight-through / battery discharge, in watts |
| 整机功率 | adapter input minus what the battery absorbs (or plus what it supplies) |
| 电池 | current end / start thresholds, capacity and battery temperature |
| 画面翻转 | 180° flip switch (restarts the game session, ~a few seconds) |

## How the charging part works

The plugin itself never writes sysfs. It only records two files:

```
/var/lib/direct-power/state/mode        auto | limit | full
/var/lib/direct-power/state/threshold   55 | 70 | 80
```

A `battery-care.service` + 5 s timer + udev rule (installed by the plugin on
load, and by `install.sh`) applies them:

- `auto` — while a Steam game runs the window is `threshold / threshold-10`;
  back at the desktop it charges to 100 %.
- `limit` — always `threshold / threshold-10`.
- `full` — always 100 / 95.

**Firmware floor:** the Y700 EC silently clamps `charge_control_end_threshold`
below 55 and `charge_control_start_threshold` below 50, so 55 % is the real
lower bound and 40 % is not offered.

## How the flip part works

The panel cannot reach the root-only Armada control daemon
(`/run/armada/control.sock`), so the switch writes `/var/lib/direct-power/state/flip-request`
and `direct-power-flip.path` runs `direct-power-flip` as root. That helper writes
`/etc/armada/display-orientation.conf` (the same file *Freedom Control → 覆盖游戏模式
显示方向* uses), asks the daemon to restart the game session, and leaves
`flip-result` behind for the panel to read. Because the orientation is only read when
gamescope starts, the restart is part of the flip.

## Install

The plugin declares `"flags": ["root"]`, so Decky starts it as root and the
system half (5 s window unit, udev rule, flip helper) installs itself on the
first load. Root executables live in `/var/lib/direct-power/bin` (root-owned); only `mode`,
`threshold` and the flip request/result live in the group-writable `/var/lib/direct-power/state`.
If your loader still runs it unprivileged, install once by hand:

```bash
sudo bash install.sh      # installs units + fixups, keeps existing settings
sudo systemctl restart plugin_loader.service
```

`install.sh` is idempotent and re-runnable after plugin updates; it migrates
settings from the old `/var/lib/battery-care` layout. Without the units the panel still
renders telemetry and remembers settings, but the charge window will not
follow (the plugin logs a hint saying exactly this).

### Flip

The panel cannot talk to `/run/armada/control.sock` (root-only), so flipping
writes `/var/lib/direct-power/state/flip-request` and `direct-power-flip.path` runs
`direct-power-flip` as root: it writes `/etc/armada/display-orientation.conf`,
restarts the game session and leaves the result for the panel to read.

## Build

```bash
pnpm install
pnpm build      # rollup -> dist/index.js
```

`dist/` is intentionally git-ignored; the release ZIP must still contain it.

## Release asset

Tag `direct-power-v1.0.0`, asset `direct-power-v1.0.0.zip`, with a single
top-level `direct-power/` directory containing `plugin.json`, `main.py`,
`package.json`, `dist/index.js`, `system/`, `install.sh`, `uninstall.sh`,
`README.md` and `LICENSE`.

## License

MIT

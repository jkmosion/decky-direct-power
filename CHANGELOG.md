# Changelog

## 1.0.1 — 2026-12-02

Security and packaging fix for the bundled image.

- Declare `"flags": ["root"]` (Decky only honours the exact `root` string), so the
  system half installs itself on the first load after an image update instead of
  waiting for a manual `install.sh`.
- Split the runtime layout: root-run executables live in `/var/lib/direct-power/bin`
  (root-owned), while `mode`, `threshold` and the flip request/result live in the
  group-writable `/var/lib/direct-power/state`. Previously the executables sat in a
  group-writable directory, so that group could replace a root-run script.
- `install.sh` migrates settings from the old `/var/lib/battery-care` layout.
- Seed `state/mode` (auto) and `state/threshold` (55) on first root load, so the
  panel never shows an unset default; keep `state/` at `2775 root:<plugin group>`
  instead of resetting it to `755` after install.

## 1.0.0 — 2026-12-02

First release: merges the former `battery-care` and `decky-flip` plugins.

- One panel: the battery rows are titled **旁路供电** (bypass power) and carry the
  charge window (auto / limit / full, 55 · 70 · 80 %), live power telemetry (adapter,
  battery, system watts, supply state); the **屏幕方向** section sits directly below
  them with the 180° flip switch.
- Charge window is applied by `battery-care.service` (5 s timer + udev rule) so
  it keeps working even when Decky reloads or the panel is closed.
- 55 % is documented in the UI as the EC firmware floor; start threshold is
  clamped to `max(50, threshold - 10)`.
- Decky loads plugins unprivileged: the panel writes state files only, and
  `install.sh` installs the system half once. Flipping goes through a root-side
  path unit (`direct-power-flip.path`) instead of the root-only control socket.
- `tools/build_release.py` builds a release ZIP with the single top-level
  `direct-power/` directory that `decky/plugin-sources.json` expects.

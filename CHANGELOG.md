# Changelog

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

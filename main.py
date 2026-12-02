#!/usr/bin/env python
"""Direct Power — Decky backend (v1.0.0).

Merges two formerly separate plugins:

* Battery Care: the backend only writes two small files under
  /var/lib/direct-power/state. All sysfs writes happen in ``battery-care`` (a bash
  script) run by ``battery-care.service``; a 5 s timer and a udev rule keep it
  applied without this plugin being involved.

    mode      : auto | limit | full
    threshold : 55 | 70 | 80   (charge window upper bound, floor = threshold - 10)

* Screen flip: talks to the Armada control daemon (/run/armada/control.sock)
  and flips the gamescope session between upright and upside-down (180°).
  The orientation is stored in /etc/armada/display-orientation.conf by the
  daemon, so it stays in sync with Freedom Control's own override.
"""

import asyncio
import logging
import os
import subprocess
import time
from pathlib import Path

BASE_DIR = "/var/lib/direct-power"
BIN_DIR = BASE_DIR + "/bin"
STATE_DIR = BASE_DIR + "/state"
MODE_FILE = STATE_DIR + "/mode"
THR_FILE = STATE_DIR + "/threshold"
SERVICE = "battery-care.service"
TIMER = "battery-care.timer"
PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))
VERSION = "1.0.1"

POWER_SUPPLY = "/sys/class/power_supply"

CONTROL_SOCKET = "/run/armada/control.sock"
ORIENTATION_CONFIG = Path("/etc/armada/display-orientation.conf")
FLIP_REQUEST = STATE_DIR + "/flip-request"
FLIP_RESULT = STATE_DIR + "/flip-result"
VALID_ORIENTATIONS = ("normal", "left", "right", "upsidedown")

# The Y700 family ships a native portrait panel; landscape comes from "right".
FALLBACK_DEFAULT = "right"
FLIPPED = "left"
UPRIGHT = "right"

MODES = ("auto", "limit", "full")
# The EC on the Legion Y700 silently clamps end_threshold below 55 and
# start_threshold below 50, so 55 is the real lower bound; 40 is not offered.
THRESHOLDS = (55, 70, 80)
END_MIN = 55
START_MIN = 50

MODE_LABELS = {
    "auto": "自动：游戏中限制在 {t}%，回主界面充到 100%",
    "limit": "按阈值：始终限制在 {t}%（低于 {f}% 才补）",
    "full": "始终充满：一直充到 100%",
}

# (packaged source, absolute target, mode)
SYSTEM_FILES = (
    ("system/battery-care", BIN_DIR + "/battery-care", 0o755),
    ("system/battery-care-mode", BIN_DIR + "/battery-care-mode", 0o755),
    ("system/direct-power-flip", BIN_DIR + "/direct-power-flip", 0o755),
    ("system/battery-care.service", "/etc/systemd/system/" + SERVICE, 0o644),
    ("system/battery-care.timer", "/etc/systemd/system/" + TIMER, 0o644),
    ("system/direct-power-flip.service", "/etc/systemd/system/direct-power-flip.service", 0o644),
    ("system/direct-power-flip.path", "/etc/systemd/system/direct-power-flip.path", 0o644),
    ("system/90-battery-care.rules", "/etc/udev/rules.d/90-battery-care.rules", 0o644),
    (
        "system/polkit-1/rules.d/50-battery-care.rules",
        "/etc/polkit-1/rules.d/50-battery-care.rules",
        0o644,
    ),
)

logger = logging.getLogger("direct-power")


# --------------------------------------------------------------------------
# generic helpers
# --------------------------------------------------------------------------
def _read(path, default=""):
    try:
        with open(path, "r") as fh:
            return fh.read().strip()
    except OSError:
        return default


def _int(path, default=0):
    try:
        return int(float(_read(path, str(default)) or default))
    except (TypeError, ValueError):
        return default


def _run(argv):
    try:
        subprocess.run(
            argv, check=False, timeout=15,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        return True
    except Exception:
        logger.debug("command failed: %s", argv, exc_info=True)
        return False


# --------------------------------------------------------------------------
# battery side
# --------------------------------------------------------------------------
def _supply_dirs():
    try:
        return sorted(os.listdir(POWER_SUPPLY))
    except OSError:
        return []


def battery_dir():
    """Directory of the battery node, whatever the board calls it."""
    for name in _supply_dirs():
        path = os.path.join(POWER_SUPPLY, name)
        if _read(path + "/type") == "Battery":
            return path
    return os.path.join(POWER_SUPPLY, "battery")


def usb_dir():
    """Directory of the USB/DC input node."""
    names = _supply_dirs()
    for name in ("qcom-battmgr-usb", "usb", "ucsi-source-psy-USBC000:001", "DCPort"):
        if name in names:
            return os.path.join(POWER_SUPPLY, name)
    for name in names:
        if _read(os.path.join(POWER_SUPPLY, name) + "/type") in ("USB", "Mains"):
            return os.path.join(POWER_SUPPLY, name)
    return os.path.join(POWER_SUPPLY, "qcom-battmgr-usb")


def _game_process():
    """Return a hint string when a Steam game process is found, else ""."""
    try:
        pids = [p for p in os.listdir("/proc") if p.isdigit()]
    except OSError:
        return ""
    for pid in pids:
        try:
            exe = os.readlink("/proc/%s/exe" % pid)
        except OSError:
            exe = ""
        if "/steamapps/common/" in exe:
            return "exe:%s" % pid
        try:
            with open("/proc/%s/cmdline" % pid, "rb") as fh:
                cmd = fh.read().decode("utf-8", "replace").replace("\0", " ")
        except OSError:
            continue
        if "AppId=" in cmd:
            return "appid:%s" % pid
        if "/steamapps/common/" in cmd:
            return "cmdline:%s" % pid
    return ""


def _supply(i_bat_ua, online):
    if i_bat_ua > 100000:
        return "charging"
    if i_bat_ua < -100000:
        return "battery"
    return "direct" if online else "idle"


def _install_system_files():
    """Copy the packaged units into place. Idempotent; only rewrites on change.

    The plugin declares ``flags: ["root"]``, so Decky starts it as root and the
    system half installs itself on the first load after an image update. Root
    executables go to ``/var/lib/direct-power/bin`` (root-owned, not writable by
    the plugin group); only the small state files sit in the group-writable
    ``state`` directory. If a loader still runs the plugin unprivileged this is
    a warning: the panel keeps working, and ``sudo bash install.sh`` installs
    the same files once.
    """
    if os.geteuid() != 0:
        logger.info(
            "not running as root: system units untouched, "
            "run `sudo bash install.sh` once if charging does not follow the panel"
        )
        return
    try:
        os.makedirs(STATE_DIR, mode=0o2775, exist_ok=True)
        os.chmod(STATE_DIR, 0o2775)
        os.chown(STATE_DIR, 0, os.stat("/var/home/armada").st_gid)
    except OSError as exc:
        logger.info("state directory %s left as-is: %s", STATE_DIR, exc)

    changed = []
    try:
        plugin_gid = os.stat("/var/home/armada").st_gid
    except OSError:
        plugin_gid = None
    for name, value in (("mode", "auto"), ("threshold", str(THRESHOLDS[0]))):
        path = os.path.join(STATE_DIR, name)
        if os.path.exists(path):
            continue
        try:
            with open(path, "w") as fh:
                fh.write(value + "\n")
            os.chmod(path, 0o664)
            if plugin_gid is not None:
                os.chown(path, 0, plugin_gid)
            changed.append(path)
        except OSError as exc:
            logger.info("cannot seed %s: %s", path, exc)

    for src, dst, mode in SYSTEM_FILES:
        src_path = os.path.join(PLUGIN_DIR, src)
        try:
            with open(src_path, "rb") as fh:
                data = fh.read()
        except OSError:
            logger.warning("packaged file missing: %s", src_path)
            continue
        try:
            with open(dst, "rb") as fh:
                if fh.read() == data:
                    continue
        except OSError:
            pass
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, "wb") as fh:
                fh.write(data)
            os.chmod(dst, mode)
            os.chown(dst, 0, 0)
            changed.append(dst)
        except OSError:
            logger.exception("cannot install %s", dst)

    if not changed:
        logger.info("system files already up to date")
    else:
        logger.info("installed %s", ", ".join(changed))

    if any(p.startswith("/etc/systemd/") for p in changed):
        _run(["systemctl", "daemon-reload"])
    if any(p.startswith("/etc/udev/") for p in changed):
        _run(["udevadm", "control", "--reload"])
    if any(p.startswith(BASE_DIR) for p in changed):
        _run(["chmod", "755", BIN_DIR])

    _run(["systemctl", "enable", "--now", TIMER])
    _run(["systemctl", "enable", "--now", "direct-power-flip.path"])


def _apply_now():
    _run(["systemctl", "restart", SERVICE])


def _battery_snapshot():
    bat = battery_dir()
    usb = usb_dir()

    mode = _read(MODE_FILE, "auto") or "auto"
    if mode == "care":  # legacy name, kept for old installs
        mode = "limit"
    if mode not in MODES:
        mode = "auto"

    thr = _int(THR_FILE, 80)
    if thr not in THRESHOLDS:
        thr = 80
    if thr < END_MIN:
        thr = END_MIN
    floor = max(START_MIN, thr - 10)

    hint = _game_process()
    ingame = bool(hint)
    eff = ("limit" if ingame else "full") if mode == "auto" else mode

    bat_ua = _int(bat + "/current_now")
    bat_uv = _int(bat + "/voltage_now")
    usb_ua = _int(usb + "/current_now")
    usb_uv = _int(usb + "/voltage_now")
    online = _read(usb + "/online", "0") == "1"

    return {
        "mode": mode,
        "label": MODE_LABELS[mode].format(t=thr, f=floor),
        "threshold": thr,
        "floor": floor,
        "ingame": ingame,
        "hint": hint,
        "eff": eff,
        "end": _int(bat + "/charge_control_end_threshold"),
        "start": _int(bat + "/charge_control_start_threshold"),
        "capacity": _int(bat + "/capacity", -1),
        "status": _read(bat + "/status", "Unknown"),
        "temp": round(_int(bat + "/temp") / 10.0, 1),
        "online": online,
        "bat_ma": round(bat_ua / 1000.0),
        "bat_w": round(bat_uv * bat_ua / 1e12, 2),
        "usb_w": round(usb_uv * usb_ua / 1e12, 2),
        # system load = what the adapter delivers minus what the battery
        # absorbs; a discharge (negative bat_w) adds to the load instead.
        "total_w": round(usb_uv * usb_ua / 1e12 - bat_uv * bat_ua / 1e12, 2),
        "supply": _supply(bat_ua, online),
        "battery_path": bat,
        "usb_path": usb,
    }


def _write_state(name, text):
    path = os.path.join(STATE_DIR, name)
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        with open(path, "w") as fh:
            fh.write(text + "\n")
    except OSError as exc:
        logger.warning("cannot write %s: %s", path, exc)
        raise RuntimeError(
            "无法写入 %s（%s）。请在平板终端执行一次：sudo bash install.sh" % (path, exc.strerror)
        ) from exc
    try:
        os.chmod(path, 0o644)
    except OSError:
        pass
    logger.info("%s -> %s", name, text)
    _apply_now()


# --------------------------------------------------------------------------
# display side
# --------------------------------------------------------------------------
def _request_flip(flipped, timeout=30.0):
    """Ask the root-side helper to flip and wait for its verdict.

    The panel runs unprivileged, so it cannot write /etc/armada or talk to
    /run/armada/control.sock. It drops a request file instead and
    direct-power-flip.path (installed by install.sh) runs the helper as root,
    which writes the config, restarts the game session and leaves a result.
    """
    try:
        os.remove(FLIP_RESULT)
    except OSError:
        pass

    try:
        with open(FLIP_REQUEST, "w") as fh:
            fh.write("flip\n" if flipped else "unflip\n")
    except OSError as exc:
        raise RuntimeError(
            "无法写入翻转请求（%s）；请先在平板终端执行 sudo bash install.sh" % exc.strerror
        ) from exc

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with open(FLIP_RESULT, "r") as fh:
                answer = fh.read().strip()
        except OSError:
            answer = ""
        if answer.startswith("ok:"):
            return answer[3:]
        if answer.startswith("err:"):
            raise RuntimeError(answer[4:].strip() or "翻转失败")
        time.sleep(0.2)

    raise RuntimeError(
        "等待翻转服务超时；确认已执行 sudo bash install.sh（会安装 direct-power-flip.path）"
    )


def _read_override():
    """Return the orientation stored in the override file, or ""."""
    try:
        content = ORIENTATION_CONFIG.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""
    value = ""
    for line in content.splitlines():
        key, _, raw = line.partition("=")
        if key.strip() != "orientation":
            continue
        candidate = raw.strip()
        value = candidate if candidate in VALID_ORIENTATIONS else ""
    return value


def _default_orientation():
    candidate = os.environ.get("ARMADA_PANEL_ORIENTATION", "").strip()
    return candidate if candidate in VALID_ORIENTATIONS else FALLBACK_DEFAULT


def _display_snapshot():
    stored = _read_override()
    effective = stored or _default_orientation()
    return {
        "stored": stored,
        "effective": effective,
        "default": _default_orientation(),
        "flipped": effective == FLIPPED,
    }


def _apply_flip(flipped):
    return _request_flip(flipped)


# --------------------------------------------------------------------------
# plugin
# --------------------------------------------------------------------------
def _snapshot():
    state = {"version": VERSION}
    try:
        state.update(_battery_snapshot())
    except Exception:
        logger.exception("battery snapshot failed")
    try:
        state["display"] = _display_snapshot()
    except Exception:
        logger.exception("display snapshot failed")
        state["display"] = {}
    return state


class Plugin:
    async def get_state(self):
        return await asyncio.to_thread(_snapshot)

    async def set_mode(self, mode):
        if mode == "care":  # legacy name
            mode = "limit"
        if mode not in MODES:
            raise ValueError("mode must be one of %s" % (MODES,))
        await asyncio.to_thread(_write_state, "mode", mode)
        return await asyncio.to_thread(_snapshot)

    async def set_threshold(self, value):
        value = int(value)
        if value not in THRESHOLDS:
            raise ValueError("threshold must be one of %s" % (THRESHOLDS,))
        await asyncio.to_thread(_write_state, "threshold", str(value))
        return await asyncio.to_thread(_snapshot)

    async def set_flip(self, enabled):
        target = await asyncio.to_thread(_apply_flip, bool(enabled))
        logger.info("orientation -> %s (game mode restarted by the root helper)", target)
        return await asyncio.to_thread(_snapshot)

    async def reset(self):
        """Charge fully again, e.g. before uninstalling."""
        await asyncio.to_thread(_write_state, "mode", "full")
        return await asyncio.to_thread(_snapshot)

    async def _main(self):
        logger.info("direct-power %s loading", VERSION)
        try:
            await asyncio.to_thread(_install_system_files)
        except Exception:
            logger.exception("system file installation failed")
        logger.info("state: %s", await asyncio.to_thread(_snapshot))

    async def _unload(self):
        # Deliberately leaves the charge window untouched: a Decky reload must
        # not flip the battery back to 100 %. Use reset() or uninstall.sh.
        logger.info("direct-power plugin unloaded; charge window left as is")

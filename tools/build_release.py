"""Build the Decky release ZIP for Direct Power.

The archive must have exactly one top-level directory whose name equals the
plugin's ``directory`` in the ArmadaOS ``decky/plugin-sources.json`` entry, and
it must contain plugin.json, main.py and dist/index.js inside that directory.

    python tools/build_release.py            # -> release/direct-power-v<version>.zip
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME = "direct-power"
FILES = (
    "plugin.json",
    "main.py",
    "package.json",
    "install.sh",
    "uninstall.sh",
    "README.md",
    "README.zh-CN.md",
    "LICENSE",
)
DIRS = ("dist", "system", "assets")
# Source maps and OS junk do not belong in a release asset.
EXCLUDED_SUFFIXES = (".map",)
EXCLUDED_NAMES = (".DS_Store", "Thumbs.db")


def main() -> int:
    pkg = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    version = pkg["version"]
    asset = f"{NAME}-v{version}.zip"
    out_dir = ROOT / "release"
    out_dir.mkdir(exist_ok=True)

    missing = [f for f in FILES if not (ROOT / f).is_file()]
    missing += [d for d in DIRS if not (ROOT / d).is_dir()]
    if not (ROOT / "dist" / "index.js").is_file():
        missing.append("dist/index.js (run `pnpm build` first)")
    if missing:
        print("missing:", ", ".join(missing), file=sys.stderr)
        return 1

    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / NAME
        stage.mkdir()
        for name in FILES:
            shutil.copy2(ROOT / name, stage / name)
        for name in DIRS:
            shutil.copytree(ROOT / name, stage / name)

        target = out_dir / asset
        written = 0
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
            for path in sorted(stage.rglob("*")):
                if not path.is_file():
                    continue
                if path.name in EXCLUDED_NAMES or path.name.endswith(EXCLUDED_SUFFIXES):
                    print("skip:", path.relative_to(stage.parent).as_posix())
                    continue
                zf.write(path, path.relative_to(stage.parent).as_posix())
                written += 1

    print(target)
    print("top-level:", NAME, "| files:", written)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

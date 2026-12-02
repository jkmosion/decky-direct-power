#!/usr/bin/env python3
"""Check that a Direct Power release satisfies ArmadaOS bundled-plugin rules.

Runs the same checks as upstream ``build_files/resolve-plugin-sources.py``.
Two modes:

    # published release (real GitHub API; catches problems before the PR)
    python tools/check_release.py <owner>/<repo> <asset-pattern> <directory> [expected-version]

    # local build (no network; use this before uploading)
    python tools/check_release.py --local release/direct-power-v1.0.0.zip [directory] [expected-version]

Examples:
    python tools/check_release.py jkmosion/decky-direct-power direct-power-v*.zip direct-power 1.0.0
    python tools/check_release.py --local release/direct-power-v1.0.0.zip direct-power 1.0.0

Exit code 0 only when every check passes.
"""

from __future__ import annotations

import fnmatch
import hashlib
import io
import json
import os
import sys
import urllib.error
import urllib.request
import zipfile

API_ROOT = "https://api.github.com"
REQUIRED_FILES = ("plugin.json", "main.py", "dist/index.js")
# Files upstream rejects outright or that we do not want to publish.
FORBIDDEN_SUFFIXES = (".map", ".pem", ".key", ".env")
WANTED_PLUGIN_KEYS = ("name", "author", "flags", "api_version")


def _headers() -> dict[str, str]:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "direct-power-release-check"}
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = "Bearer " + token
    return headers


_CONTEXT = None
_INSECURE = False


def _context():
    global _CONTEXT
    if _CONTEXT is None:
        import ssl

        if _INSECURE or os.environ.get("CHECK_RELEASE_INSECURE") == "1":
            _CONTEXT = ssl._create_unverified_context()  # noqa: SLF001 - explicit opt-in
        else:
            _CONTEXT = ssl.create_default_context()
    return _CONTEXT


def _open(request: urllib.request.Request, timeout: int):
    context = _context()
    if context is None:
        return urllib.request.urlopen(request, timeout=timeout)
    return urllib.request.urlopen(request, timeout=timeout, context=context)


def _get_json(url: str) -> dict:
    with _open(urllib.request.Request(url, headers=_headers()), 60) as response:
        return json.loads(response.read().decode("utf-8"))


def _get_bytes(url: str) -> bytes:
    with _open(urllib.request.Request(url, headers=_headers()), 180) as response:
        return response.read()


def fail(message: str) -> int:
    print("FAIL: " + message, file=sys.stderr)
    return 1


def check_archive(data: bytes, directory: str, expected_version: str | None) -> int:
    """Validate one release ZIP against the upstream resolver contract."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        return fail("asset is not a ZIP")

    names = [info.filename for info in archive.infolist() if not info.is_dir()]
    bad = [name for name in names if name.endswith(FORBIDDEN_SUFFIXES)]
    if bad:
        return fail("ZIP contains files that should not ship: %s" % ", ".join(sorted(bad)))

    tops = sorted({entry.split("/", 1)[0] for entry in names})
    if tops != [directory]:
        return fail(
            "ZIP must have exactly one top-level directory %r, found %r" % (directory, tops)
        )
    for required in REQUIRED_FILES:
        if "%s/%s" % (directory, required) not in names:
            return fail("ZIP is missing %s/%s" % (directory, required))
    for required in ("package.json", "plugin.json"):
        if "%s/%s" % (directory, required) not in names:
            return fail("ZIP is missing %s/%s" % (directory, required))

    try:
        package = json.loads(archive.read("%s/package.json" % directory).decode("utf-8"))
    except (KeyError, ValueError) as exc:
        return fail("cannot read %s/package.json: %s" % (directory, exc))
    version = str(package.get("version") or "")
    print("  package.json version: %s" % (version or "<empty>"))
    if not version or version == "0.0.0":
        return fail("package.json version is empty or 0.0.0")
    if expected_version and version != expected_version:
        return fail("package.json version %r != expected %r" % (version, expected_version))

    try:
        manifest = json.loads(archive.read("%s/plugin.json" % directory).decode("utf-8"))
    except (KeyError, ValueError) as exc:
        return fail("cannot read %s/plugin.json: %s" % (directory, exc))
    missing = [key for key in WANTED_PLUGIN_KEYS if not manifest.get(key)]
    if missing:
        return fail("plugin.json is missing %s" % ", ".join(missing))
    if manifest.get("name") != "Direct Power":
        return fail("plugin.json name is %r, expected 'Direct Power'" % manifest.get("name"))
    flags = manifest.get("flags") or []
    if "root" not in flags:
        print("  note: flags lacks root; the panel runs unprivileged and needs sudo bash install.sh once")

    image = ((manifest.get("publish") or {}).get("image") or "").strip()
    if image and "YOUR_GITHUB_USER" in image:
        return fail("plugin.json publish.image still has the YOUR_GITHUB_USER placeholder")
    print("  plugin.json: name=%s author=%s flags=%s" % (
        manifest.get("name"), manifest.get("author"), manifest.get("flags")))
    print("  files: %d in %s/" % (len(names), directory))
    return 0


def main(argv: list[str]) -> int:
    global _INSECURE
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001 - not a tty / older Python
            pass
    argv = [item for item in argv if item != "--insecure"]
    _INSECURE = "--insecure" in sys.argv

    if "--local" in argv:
        index = argv.index("--local")
        if index + 1 >= len(argv):
            print("usage: check_release.py --local <zip> [directory] [expected-version]", file=sys.stderr)
            return 2
        path = argv[index + 1]
        rest = [item for item in argv[index + 2:] if not item.startswith("--")]
        directory = rest[0] if rest else "direct-power"
        expected_version = rest[1] if len(rest) > 1 else None
        try:
            with open(path, "rb") as handle:
                data = handle.read()
        except OSError as exc:
            return fail("cannot read %s: %s" % (path, exc))
        print("local: %s (%d bytes)" % (path, len(data)))
        status = check_archive(data, directory, expected_version)
        if status == 0:
            print("OK: %s is ready to upload as a Release asset" % os.path.basename(path))
        return status

    if len(argv) < 4:
        print(__doc__.strip().splitlines()[0], file=sys.stderr)
        return 2
    repository, pattern, directory = argv[1], argv[2], argv[3]
    expected_version = argv[4] if len(argv) > 4 else None

    try:
        release = _get_json("%s/repos/%s/releases/latest" % (API_ROOT, repository))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return fail(
                "https://api.github.com/repos/%s/releases/latest returned 404 —— "
                "仓库不存在、是私有仓库，或还没有发布任何 Release" % repository
            )
        return fail("GitHub API %s: %s" % (exc.code, exc.reason))
    except urllib.error.URLError as exc:
        reason = str(getattr(exc, "reason", exc))
        if "CERTIFICATE_VERIFY_FAILED" in reason or "certificate verify failed" in reason:
            return fail(
                "TLS 证书校验失败（常见于公司代理或中转代理）。确认代理可信后加 --insecure 重跑：\n"
                "  python tools/check_release.py %s %r %s --insecure" % (repository, pattern, directory)
            )
        return fail("cannot reach GitHub: %s" % reason)

    tag = release.get("tag_name")
    print("release: %s (%s)" % (tag, release.get("published_at")))
    if release.get("draft"):
        return fail("release %s is a draft" % tag)
    if release.get("prerelease"):
        return fail("release %s is a prerelease" % tag)

    assets = release.get("assets") or []
    matches = [a for a in assets if fnmatch.fnmatchcase(a.get("name", ""), pattern)]
    for asset in assets:
        print("  asset: %s (%s bytes, digest=%s)" % (asset.get("name"), asset.get("size"), asset.get("digest") or "none"))
    if len(matches) != 1:
        return fail(
            "expected exactly one asset matching %r, found %d" % (pattern, len(matches))
        )

    asset = matches[0]
    name = asset["name"]
    size = int(asset.get("size") or 0)
    digest = (asset.get("digest") or "").lower()
    if not digest.startswith("sha256:") or len(digest) != len("sha256:") + 64:
        return fail("%s has no sha256:<64hex> digest (re-upload the asset)" % name)

    data = _get_bytes(asset["browser_download_url"])
    if len(data) != size:
        return fail("%s: size mismatch (api %d, download %d)" % (name, size, len(data)))
    actual = "sha256:" + hashlib.sha256(data).hexdigest()
    if actual != digest:
        return fail("%s: sha256 mismatch (api %s, download %s)" % (name, digest, actual))
    print("  digest ok, downloaded %d bytes" % len(data))

    status = check_archive(data, directory, expected_version)
    if status == 0:
        print("OK: %s is ready for decky/plugin-sources.json" % name)
    return status


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

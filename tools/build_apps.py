#!/usr/bin/env python3
"""Build, package and sign every app in apps/<id>/ into dist/<id>.kapp, and optionally update
catalog/index.json.

    python3 tools/build_apps.py                  # build and sign all apps into dist/
    python3 tools/build_apps.py --catalog        # ... and rewrite catalog/index.json
    python3 tools/build_apps.py --dir apps/orb   # just one app tree

Each app is compiled with zig (wasm32-wasi reactor) against the vendored SDK in sdk/, packed as a
STORED ZIP of app.json + app.wasm (+ icon.bin / icon.rgb) + sha256.txt, and signed by
tools/sign_app.py (signature.bin, ECDSA P-256). The system calls an app may import are the NAT
natives of firmware/components/wasm/wasm_apps.c: NAT_ALLOWLIST below is the copy CI uses, since
CI has no firmware checkout; --firmware PATH re-derives it from a real firmware tree (default
../waveshare, used when it looks like one).

A tag release passes --catalog: the built packages replace their entries in catalog/index.json,
entries for apps not built in this run are kept, and the list is sorted by id. An app's icon.rgb
is also copied to catalog/icons/<id>.rgb and its entry gets an icon_url, so the store can show
the icon before the app is installed.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APPS = os.path.join(ROOT, "apps")
DIST = os.path.join(ROOT, "dist")
CATALOG = os.path.join(ROOT, "catalog/index.json")
ICONS = os.path.join(ROOT, "catalog/icons")
FIRMWARE = os.path.join(os.path.dirname(ROOT), "waveshare")
DEFAULT_KEY = os.path.join(ROOT, "keys/store_private.pem")

# The system natives an app may import: NAT("name") entries of
# firmware/components/wasm/wasm_apps.c. Update this list together with tools/sync-sdk.sh — the
# sync counts both sides and complains; --firmware PATH reads the real table when it is around.
NAT_ALLOWLIST = {
    "kvadra_battery",
    "kvadra_net_cancel",
    "kvadra_net_free",
    "kvadra_net_request",
    "kvadra_net_result",
    "kvadra_net_window",
    "kvadra_setting_get",
    "kvadra_setting_set",
    "kvadra_wifi_state",
    "os_app_home",
    "os_app_launch",
    "os_chart_push",
    "os_font_height",
    "os_icon_size",
    "os_log",
    "os_node_animate_pos",
    "os_node_chart",
    "os_node_destroy",
    "os_node_glass",
    "os_node_glass_raised",
    "os_node_group",
    "os_node_icon",
    "os_node_on_tap",
    "os_node_orb",
    "os_node_orb_state",
    "os_node_pager",
    "os_node_rect",
    "os_node_scroll",
    "os_node_set_color",
    "os_node_set_opacity",
    "os_node_set_pos",
    "os_node_set_size",
    "os_node_set_text",
    "os_node_set_visible",
    "os_node_slider",
    "os_node_slider_fill",
    "os_node_text",
    "os_pager_page",
    "os_scroll_content",
    "os_scroll_link_opacity",
    "os_scroll_offset",
    "os_slider_set",
    "os_text_input",
    "os_text_width",
}

PERMISSIONS = re.compile(r"^(net|storage|mic|notify)(:\S+)?$")
VERSION = re.compile(r"^\d+\.\d+\.\d+$")
APP_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,30}$")


def leb(data, i):
    """Unsigned LEB128 at i -> (value, next index)"""
    v = shift = 0
    while True:
        b = data[i]
        i += 1
        v |= (b & 0x7F) << shift
        shift += 7
        if b < 0x80:
            return v, i


def wasm_imports(path):
    """(module, name) of every function import (copied from the firmware's build_wasm_apps.py)"""
    data = open(path, "rb").read()
    i, out = 8, []
    while i < len(data):
        sid, size = data[i], None
        size, i = leb(data, i + 1)
        end = i + size
        if sid == 2:
            n, i = leb(data, i)
            for _ in range(n):
                ln, i = leb(data, i)
                mod = data[i:i + ln].decode()
                i += ln
                ln, i = leb(data, i)
                name = data[i:i + ln].decode()
                i += ln
                kind = data[i]
                i += 1
                if kind == 0:
                    _, i = leb(data, i)
                    out.append((mod, name))
                elif kind == 1:
                    i += 1
                    flags, i = leb(data, i)
                    _, i = leb(data, i)
                    if flags & 1:
                        _, i = leb(data, i)
                elif kind == 2:
                    flags, i = leb(data, i)
                    _, i = leb(data, i)
                    if flags & 1:
                        _, i = leb(data, i)
                else:
                    i += 2
        i = end
    return out


def fail(app, message):
    sys.exit(f"{app}: {message}")


def load_manifest(app, src):
    """Parse and validate apps/<app>/app.json"""
    path = os.path.join(src, "app.json")
    try:
        with open(path, encoding="utf-8") as f:
            manifest = json.load(f)
    except (OSError, ValueError) as e:
        fail(app, f"app.json: {e}")
    if not isinstance(manifest, dict):
        fail(app, "app.json is not an object")

    for key in ("id", "name", "version", "api", "color", "summary"):
        if key not in manifest:
            fail(app, f"app.json has no \"{key}\"")
    if manifest["id"] != app:
        fail(app, f"app.json id is \"{manifest['id']}\", the directory is \"{app}\"")
    if not APP_ID.match(str(manifest["id"])):
        fail(app, f"bad id \"{manifest['id']}\" (lower-case, digits, - and _, at most 31 chars)")
    if not isinstance(manifest["name"], str) or not manifest["name"].strip():
        fail(app, "name must be a non-empty string")
    if not isinstance(manifest["version"], str) or not VERSION.match(manifest["version"]):
        fail(app, f"version \"{manifest['version']}\" is not X.Y.Z")
    if isinstance(manifest["api"], bool) or not isinstance(manifest["api"], int):
        fail(app, f"api must be an integer, not {manifest['api']!r}")
    color = manifest["color"]
    if (not isinstance(color, list) or len(color) != 3
            or not all(isinstance(c, int) and not isinstance(c, bool) and 0 <= c <= 255 for c in color)):
        fail(app, f"color must be [r, g, b] in 0..255, not {color!r}")
    summary = manifest["summary"]
    if not isinstance(summary, str) or not summary.strip() or "\n" in summary:
        fail(app, "summary must be a non-empty one-line string")
    permissions = manifest.get("permissions", [])
    if not isinstance(permissions, list) or not all(
            isinstance(p, str) and PERMISSIONS.match(p) for p in permissions):
        fail(app, f"permissions must be a list from net/storage/mic/notify, not {permissions!r}")
    if "icon" in manifest and (not isinstance(manifest["icon"], str) or not manifest["icon"]):
        fail(app, "icon must be an OS_ICON_* name without the prefix")
    return manifest


def firmware_natives(path):
    """The NAT allowlist from a firmware checkout, or None when path is not one"""
    host = os.path.join(path, "firmware/components/wasm/wasm_apps.c")
    if not os.path.isfile(host):
        return None
    with open(host, encoding="utf-8") as f:
        return set(re.findall(r'NAT\("(\w+)"', f.read()))


def compile_app(app, src, natives, tmp):
    """zig cc -> tmp/<app>/app.wasm, checked against the allowlist"""
    sources = sorted(os.path.join(src, f) for f in os.listdir(src) if f.endswith(".c"))
    if not sources:
        fail(app, "no .c sources")
    out = os.path.join(tmp, app)
    os.makedirs(out)
    wasm = os.path.join(out, "app.wasm")
    cmd = ["zig", "cc", "--target=wasm32-wasi", "-mexec-model=reactor", "-O2", "-std=c11",
           "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter",
           "-I", os.path.join(ROOT, "sdk/include"),
           *sources, os.path.join(ROOT, "sdk/kvadra_app.c"),
           "-Wl,--import-symbols",
           "-Wl,-z,stack-size=16384", "-Wl,--strip-all",
           "-o", wasm]
    if subprocess.run(cmd).returncode:
        fail(app, "build failed")
    unknown = [f"{m}.{n}" for m, n in wasm_imports(wasm)
               if (m == "env" and n not in natives) or m not in ("env", "wasi_snapshot_preview1")]
    if unknown:
        fail(app, f"imports the system does not provide: {', '.join(unknown)}")
    return wasm


def write_member(z, name, data):
    """A fixed-time, 0644, stored member: the package stays byte-identical for identical input"""
    info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
    info.external_attr = 0o644 << 16
    info.compress_type = zipfile.ZIP_STORED
    z.writestr(info, data)


def package_app(app, src, wasm, out_dir):
    """STORED zip of app.json, app.wasm, icons and sha256.txt (added last) -> (path, digest)"""
    path = os.path.join(out_dir, f"{app}.kapp")
    with open(os.path.join(src, "app.json"), "rb") as f:
        manifest = f.read()
    with open(wasm, "rb") as f:
        module = f.read()
    digest = hashlib.sha256(manifest + module).hexdigest()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as z:
        write_member(z, "app.json", manifest)
        write_member(z, "app.wasm", module)
        for icon in ("icon.bin", "icon.rgb"):
            icon_path = os.path.join(src, icon)
            if os.path.isfile(icon_path):
                with open(icon_path, "rb") as f:
                    write_member(z, icon, f.read())
        write_member(z, "sha256.txt", (digest + "\n").encode())
    return path, digest


def repo_owner(explicit):
    if explicit:
        return explicit
    slug = os.environ.get("GITHUB_REPOSITORY", "")
    if "/" in slug:
        return slug.split("/")[0]
    url = subprocess.run(["git", "-C", ROOT, "remote", "get-url", "origin"],
                         capture_output=True, text=True).stdout.strip()
    m = re.search(r"[:/]([^/:]+)/[^/]+?(?:\.git)?$", url)
    return m.group(1) if m else "pijng"


def publish_icons(icons):
    """icons: {id: path or None}; copy to catalog/icons/<id>.rgb, drop the file when the app has none"""
    os.makedirs(ICONS, exist_ok=True)
    for app_id, icon in icons.items():
        dest = os.path.join(ICONS, f"{app_id}.rgb")
        if icon:
            shutil.copyfile(icon, dest)
        elif os.path.isfile(dest):
            os.remove(dest)


def update_catalog(built):
    """built: {id: entry}; keep unbuilt entries, sort by id, write catalog/index.json"""
    apps = {}
    try:
        with open(CATALOG, encoding="utf-8") as f:
            for entry in json.load(f).get("apps", []):
                apps[entry["id"]] = entry
    except FileNotFoundError:
        pass
    except ValueError as e:
        sys.exit(f"catalog/index.json: {e}")
    for app_id, entry in built.items():
        previous = apps.get(app_id)
        if previous and previous.get("version") == entry["version"] and not entry["changelog"]:
            entry["changelog"] = previous.get("changelog", "")
        apps[app_id] = entry
    catalog = {
        "schema": 1,
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "apps": [apps[k] for k in sorted(apps)],
    }
    os.makedirs(os.path.dirname(CATALOG), exist_ok=True)
    with open(CATALOG, "w", encoding="utf-8") as f:
        json.dump(catalog, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"catalog: {len(catalog['apps'])} app(s) -> {os.path.relpath(CATALOG, ROOT)}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", default=APPS, help="apps source tree (default: apps/)")
    ap.add_argument("--out", default=DIST, help="output directory for the .kapp packages (default: dist/)")
    ap.add_argument("--firmware", default=FIRMWARE,
                    help="firmware checkout to re-derive the native allowlist from (default: ../waveshare)")
    ap.add_argument("--key", default=DEFAULT_KEY, help="P-256 private key in PEM (default: keys/store_private.pem)")
    ap.add_argument("--catalog", action="store_true", help="rewrite catalog/index.json from the packages")
    ap.add_argument("--owner", default=None, help="GitHub owner for the catalog URLs (default: GITHUB_REPOSITORY, git remote, or pijng)")
    args = ap.parse_args()

    apps_dir = os.path.normpath(os.path.abspath(args.dir))
    if os.path.isfile(os.path.join(apps_dir, "app.json")):
        # --dir apps/orb as well as --dir apps: one app is what a release builds
        names = [os.path.basename(apps_dir)]
        apps_dir = os.path.dirname(apps_dir)
    else:
        names = sorted(d for d in os.listdir(apps_dir) if os.path.isdir(os.path.join(apps_dir, d))) \
            if os.path.isdir(apps_dir) else []
        names = [app for app in names if os.path.isfile(os.path.join(apps_dir, app, "app.json"))]
    out_dir = os.path.abspath(args.out)
    natives = firmware_natives(os.path.abspath(args.firmware))
    if natives:
        print(f"allowlist: {len(natives)} natives from {args.firmware}")
    else:
        natives = set(NAT_ALLOWLIST)
        print(f"allowlist: {len(natives)} natives built into tools/build_apps.py")
    if not shutil.which("zig"):
        sys.exit("zig not found: install zig 0.14.0 (see README)")

    if not names:
        sys.exit(f"{apps_dir}: no apps (a directory with app.json)")
    os.makedirs(out_dir, exist_ok=True)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import sign_app

    owner = repo_owner(args.owner)
    built = {}
    icons = {}
    with tempfile.TemporaryDirectory() as tmp:
        for app in names:
            src = os.path.join(apps_dir, app)
            manifest = load_manifest(app, src)
            wasm = compile_app(app, src, natives, tmp)
            path, digest = package_app(app, src, wasm, out_dir)
            digest, sig_len = sign_app.sign(path, args.key)
            size = os.path.getsize(path)
            print(f"{app}: v{manifest['version']}, {size} bytes, sha256 {digest}, "
                  f"signature {sig_len} bytes -> {os.path.relpath(path, ROOT)}")
            icon = os.path.join(src, "icon.rgb")
            icons[app] = icon if os.path.isfile(icon) else None
            entry = {
                "id": app,
                "name": manifest["name"],
                "version": manifest["version"],
                "api": manifest["api"],
                "summary": manifest["summary"],
            }
            if icons[app]:
                entry["icon_url"] = (f"https://raw.githubusercontent.com/{owner}/kvadra-apps/"
                                     f"main/catalog/icons/{app}.rgb")
            entry.update({
                "size": size,
                "url": f"https://github.com/{owner}/kvadra-apps/releases/download/"
                       f"{app}-v{manifest['version']}/{app}.kapp",
                "sha256": digest,
                "changelog": manifest.get("changelog", ""),
            })
            built[app] = entry

    if args.catalog:
        publish_icons(icons)
        update_catalog(built)


if __name__ == "__main__":
    main()

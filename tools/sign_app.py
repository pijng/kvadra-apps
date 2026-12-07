#!/usr/bin/env python3
"""Sign (or verify) a Kvadra app package `.kapp` (ECDSA P-256, DER signature).

    tools/sign_app.py dist/weather.kapp [--key keys/store_private.pem]
    tools/sign_app.py dist/weather.kapp --verify

A package is a STORED ZIP of app.json, app.wasm, sha256.txt (the hex SHA-256 of app.json bytes
followed by app.wasm bytes, which is the file the board checks) and signature.bin (the DER
ECDSA P-256 signature of that same digest). Signing is `openssl dgst -sha256 -sign` over the
concatenated app.json + app.wasm bytes, so the signature is over exactly the digest in
sha256.txt — the convention `os/ota.c` already verifies with mbedtls, one crypto path only.

The private key never goes into the repository (keys/ is gitignored): in CI it arrives as the
secret STORE_PRIVATE_KEY and --key points at the file written from it. --verify checks the
signature against keys/store_public.pem (the public half built into the firmware).
"""
import argparse
import hashlib
import os
import subprocess
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_KEY = os.path.join(ROOT, "keys/store_private.pem")
DEFAULT_PUBLIC = os.path.join(ROOT, "keys/store_public.pem")

SIGNED = ("app.json", "app.wasm")


def write_member(z, name, data):
    """Stored member with fixed time and 0644, so a re-sign only changes signature.bin"""
    info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
    info.external_attr = 0o644 << 16
    info.compress_type = zipfile.ZIP_STORED
    z.writestr(info, data)


def read_payload(package):
    """(digest hex, app.json + app.wasm bytes) of a package"""
    try:
        with zipfile.ZipFile(package) as z:
            names = set(z.namelist())
            for name in SIGNED:
                if name not in names:
                    sys.exit(f"{package}: no {name} in the package")
            blob = z.read("app.json") + z.read("app.wasm")
    except (OSError, zipfile.BadZipFile) as e:
        sys.exit(f"{package}: {e}")
    return hashlib.sha256(blob).hexdigest(), blob


def openssl(args, **kwargs):
    try:
        return subprocess.run(["openssl", *args], capture_output=True, text=True, **kwargs)
    except FileNotFoundError:
        sys.exit("openssl not found")


def sign(package, key=DEFAULT_KEY, public=DEFAULT_PUBLIC):
    """Add sha256.txt (if missing) and signature.bin, keeping every other member. -> (hex, len)"""
    if not os.path.isfile(key):
        sys.exit(f"no such key: {key} (the store private key is not in the repository)")
    digest, blob = read_payload(package)

    with zipfile.ZipFile(package) as z:
        entries = [(info.filename, z.read(info)) for info in z.infolist()]
    if any(name == "sha256.txt" for name, _ in entries):
        stale = dict(entries)["sha256.txt"].decode().strip()
        if stale != digest:
            sys.exit(f"{package}: sha256.txt is {stale}, the content hashes to {digest}")
    entries = [(name, data) for name, data in entries if name not in ("sha256.txt", "signature.bin")]
    entries.append(("sha256.txt", (digest + "\n").encode()))

    with tempfile.TemporaryDirectory() as tmp:
        payload = os.path.join(tmp, "payload")
        sig = os.path.join(tmp, "signature.bin")
        with open(payload, "wb") as f:
            f.write(blob)
        # dgst hashes the payload itself, so the ECDSA input is SHA-256(app.json + app.wasm):
        # exactly the digest the firmware recomputes and checks signature.bin against
        r = openssl(["dgst", "-sha256", "-sign", key, "-out", sig, payload])
        if r.returncode:
            sys.exit(f"openssl failed to sign {package}: {r.stderr.strip()}")
        sig_len = os.path.getsize(sig)
        if not 68 <= sig_len <= 72:
            sys.exit(f"{package}: {sig_len}-byte signature, not a DER ECDSA P-256 one "
                     f"(68..72 bytes) — is {key} a P-256 key?")
        with open(sig, "rb") as f:
            signature = f.read()

        entries.append(("signature.bin", signature))
        tmp_zip = package + ".tmp"
        with zipfile.ZipFile(tmp_zip, "w", zipfile.ZIP_STORED) as z:
            for name, data in entries:
                write_member(z, name, data)
        os.replace(tmp_zip, package)

    if os.path.isfile(public):
        verify(package, public, quiet=True)
    return digest, sig_len


def verify(package, public=DEFAULT_PUBLIC, quiet=False):
    """Check signature.bin and sha256.txt against the public key. -> digest hex"""
    if not os.path.isfile(public):
        sys.exit(f"no such public key: {public}")
    digest, blob = read_payload(package)
    with zipfile.ZipFile(package) as z:
        names = z.namelist()
        for name in ("sha256.txt", "signature.bin"):
            if name not in names:
                sys.exit(f"{package}: no {name} in the package")
        listed = z.read("sha256.txt").decode().strip()
        signature = z.read("signature.bin")
    if listed != digest:
        sys.exit(f"{package}: sha256.txt is {listed}, the content hashes to {digest}")

    with tempfile.TemporaryDirectory() as tmp:
        payload = os.path.join(tmp, "payload")
        sig = os.path.join(tmp, "signature.bin")
        with open(payload, "wb") as f:
            f.write(blob)
        with open(sig, "wb") as f:
            f.write(signature)
        r = openssl(["dgst", "-sha256", "-verify", public, "-signature", sig, payload])
    if r.returncode or "Verified OK" not in r.stdout:
        sys.exit(f"{package}: signature does not verify with {public}: {r.stdout.strip()} {r.stderr.strip()}")
    if not quiet:
        print(f"sha256    {digest}")
        print(f"signature {len(signature)} bytes (DER ECDSA P-256)")
        print(f"verified  {public}")
    return digest


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("package", help="the .kapp to sign (or verify)")
    ap.add_argument("--key", default=DEFAULT_KEY, help="P-256 private key in PEM (default: keys/store_private.pem)")
    ap.add_argument("--public", default=DEFAULT_PUBLIC, help="P-256 public key in PEM (default: keys/store_public.pem)")
    ap.add_argument("--verify", action="store_true", help="check signature.bin and sha256.txt instead of signing")
    args = ap.parse_args()

    if not os.path.isfile(args.package):
        sys.exit(f"no such package: {args.package}")
    print(f"package   {args.package} ({os.path.getsize(args.package)} bytes)")
    if args.verify:
        verify(args.package, args.public)
        return
    digest, sig_len = sign(args.package, args.key, args.public)
    print(f"sha256    {digest}")
    print(f"signature {sig_len} bytes (DER ECDSA P-256, signature.bin)")
    if os.path.isfile(args.public):
        print(f"verified  {args.public}")


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Reject deployment secrets and local-only data before packaging or publishing."""

from __future__ import annotations

import gzip
import importlib.util
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
FORBIDDEN_PATH_PARTS = {"private", "build.tempd", "__pycache__"}
FORBIDDEN_TEXT = (
    b"/home/" + b"busta",
    b"192.168." + b"0.17",
    b"192.168." + b"0.15",
    b"00:0c:" + b"29:fc:61:26",
    b"wlp" + b"3s0",
    b"-----BEGIN " + b"PRIVATE KEY-----",
    b"-----BEGIN EC " + b"PRIVATE KEY-----",
    b"-----BEGIN RSA " + b"PRIVATE KEY-----",
    b"-----BEGIN OPENSSH " + b"PRIVATE KEY-----",
)


def check_image(path: Path) -> list[str]:
    issues: list[str] = []
    script = ROOT / "scripts/initramfs-image.py"
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("lx_rescue_initramfs_image", script)
    if spec is None or spec.loader is None:
        return ["cannot load initramfs parser"]
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    try:
        entries = module.parse_newc(gzip.decompress(path.read_bytes()))
    except (OSError, ValueError, gzip.BadGzipFile) as exc:
        return [f"invalid initramfs: {exc}"]
    shadows = [entry.data for entry in entries if module.normalized(entry.name) == module.SHADOW_PATH]
    cas = [entry.data for entry in entries if module.normalized(entry.name) == module.CA_PATH]
    if len(shadows) != 1:
        issues.append("initramfs must contain exactly one /etc/shadow")
    else:
        root_entries = [line.split(b":") for line in shadows[0].splitlines() if line.startswith(b"root:")]
        if len(root_entries) != 1 or len(root_entries[0]) < 2 or root_entries[0][1] != b"!":
            issues.append("public initramfs root account is not locked")
    if len(cas) != 1 or cas[0]:
        issues.append("public initramfs CA slot is missing or contains deployment data")
    for entry in entries:
        if b"PRIVATE KEY-----" in entry.data:
            issues.append(f"private key material in initramfs entry {entry.name}")
    return issues


def main() -> int:
    issues: list[str] = []
    for path in ROOT.rglob("*"):
        relative = path.relative_to(ROOT)
        # dist/ contains release outputs produced by package.sh; its archive
        # receives separate content checks in that script.
        if relative.parts and relative.parts[0] == "dist":
            continue
        if any(part in FORBIDDEN_PATH_PARTS for part in relative.parts):
            issues.append(f"forbidden path: {relative}")
            continue
        if not path.is_file():
            continue
        if path.suffix.lower() in {".pyc", ".pyo"} or path.name.endswith(".tempd"):
            issues.append(f"temporary file: {relative}")
        if path.name.endswith((".key", ".pem")) and "vendor/ipxe" not in relative.as_posix():
            issues.append(f"possible credential/certificate file: {relative}")
        if path.stat().st_size <= 64 * 1024 * 1024:
            try:
                data = path.read_bytes()
            except OSError as exc:
                issues.append(f"cannot read {relative}: {exc}")
                continue
            for marker in FORBIDDEN_TEXT:
                if marker in data:
                    issues.append(f"local or private marker in {relative}: {marker.decode('ascii', 'replace')}")
    image = ROOT / "artifacts/initramfs.cpio.gz"
    if image.is_file():
        issues.extend(f"{image.relative_to(ROOT)}: {item}" for item in check_image(image))
    else:
        issues.append("missing release initramfs artifact")
    kernel = ROOT / "artifacts/bzImage"
    if not kernel.is_file() or kernel.stat().st_size < 1024 * 1024:
        issues.append("missing or implausibly small x86_64 kernel artifact")
    if issues:
        for issue in issues:
            print(f"FAIL: {issue}", file=sys.stderr)
        return 1
    print("PASS: publication tree has no deployment credentials, private keys or known local identifiers; base root account is locked.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

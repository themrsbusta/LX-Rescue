#!/usr/bin/env python3
"""Download and verify pinned Alpine 3.24.4 prebuilt inputs (no compilation)."""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
ALPINE = ROOT / "vendor/alpine"
PACKAGES = ALPINE / "packages"
BASE = "https://dl-cdn.alpinelinux.org/alpine"


def digest(path: Path) -> str:
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def fetch(url: str, target: Path, expected: str, verify_only: bool) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file() and digest(target) == expected:
        return
    if verify_only:
        raise RuntimeError(f"Missing or invalid cached input: {target.relative_to(ROOT)}")
    temporary = target.with_name(target.name + ".download")
    temporary.unlink(missing_ok=True)
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "LX-Rescue-input-fetch/0.1.0"})
        with urllib.request.urlopen(request, timeout=60) as response, temporary.open("wb") as output:
            while block := response.read(1024 * 1024):
                output.write(block)
        actual = digest(temporary)
        if actual != expected:
            raise RuntimeError(f"SHA-256 mismatch for {target.name}")
        temporary.replace(target)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def checksum_file(path: Path) -> tuple[str, str]:
    fields = path.read_text(encoding="ascii").strip().split()
    if len(fields) != 2 or not re.fullmatch(r"[0-9a-fA-F]{64}", fields[0]):
        raise RuntimeError(f"Invalid checksum file: {path}")
    return fields[1], fields[0].lower()


def fetch_signature(url: str, target: Path, verify_only: bool) -> None:
    if target.is_file():
        return
    if verify_only:
        raise RuntimeError(f"Missing Alpine signature: {target.relative_to(ROOT)}")
    temporary = target.with_name(target.name + ".download")
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "LX-Rescue-input-fetch/0.1.0"})
        with urllib.request.urlopen(request, timeout=60) as response, temporary.open("wb") as output:
            while block := response.read(64 * 1024):
                output.write(block)
        temporary.replace(target)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def package_rows() -> list[tuple[str, str]]:
    rows = []
    for line in (PACKAGES / "SHA256SUMS").read_text(encoding="ascii").splitlines():
        if not line.strip():
            continue
        checksum, name = line.split(None, 1)
        name = name.lstrip("*")
        if not re.fullmatch(r"[0-9a-fA-F]{64}", checksum):
            raise RuntimeError("Invalid Alpine APK SHA256SUMS entry")
        rows.append((name, checksum.lower()))
    if not rows:
        raise RuntimeError("No Alpine APKs are listed in vendor/alpine/packages/SHA256SUMS")
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-only", action="store_true", help="verify local cache without downloading")
    args = parser.parse_args()
    try:
        for filename in (
            "alpine-netboot-3.24.4-x86_64.tar.gz",
            "alpine-minirootfs-3.24.4-x86_64.tar.gz",
        ):
            checksum_name, expected = checksum_file(ALPINE / f"{filename}.sha256")
            if checksum_name != filename:
                raise RuntimeError(f"Unexpected filename in {filename}.sha256")
            fetch(f"{BASE}/v3.24/releases/x86_64/{filename}", ALPINE / filename, expected, args.verify_only)
            signature = ALPINE / f"{filename}.asc"
            fetch_signature(f"{BASE}/v3.24/releases/x86_64/{filename}.asc", signature, args.verify_only)

        for stored_name, expected in package_rows():
            target = PACKAGES / stored_name
            plain_name = re.sub(r"\.[0-9a-fA-F]{8}(\.apk)$", r"\1", stored_name)
            if target.is_file() and digest(target) == expected:
                continue
            if args.verify_only:
                raise RuntimeError(f"Missing or invalid cached input: {target.relative_to(ROOT)}")
            last_error: Exception | None = None
            for repository in ("main", "community"):
                url = f"{BASE}/v3.24/{repository}/x86_64/{plain_name}"
                try:
                    fetch(url, target, expected, False)
                    break
                except urllib.error.HTTPError as exc:
                    if exc.code != 404:
                        raise
                    last_error = exc
            else:
                raise RuntimeError(f"Pinned APK not found on Alpine v3.24: {plain_name}") from last_error
        print(f"Verified Alpine 3.24.4 prebuilt inputs ({len(package_rows())} APKs).")
        return 0
    except (OSError, ValueError, RuntimeError, urllib.error.URLError) as exc:
        print(f"fetch-alpine-inputs: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Reject deployment secrets and local-only data before packaging or publishing."""

from __future__ import annotations

import gzip
import argparse
import hashlib
import importlib.util
import json
import re
import sys
import tarfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
FORBIDDEN_PATH_PARTS = {"private", "build.tempd", "__pycache__"}
LOCAL_ONLY_ROOTS = {"dist", "private", "build.tempd", "certs", ".git"}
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


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_corresponding_sources() -> list[str]:
    issues: list[str] = []
    try:
        inputs = json.loads((ROOT / "licenses/corresponding/SOURCE_INPUTS.json").read_text(encoding="utf-8"))
        release = inputs["release"]
        source_path = ROOT / "dist" / release["source_asset"]
        source_sums_path = ROOT / "dist" / release["source_checksums"]
        binary_path = ROOT / "dist" / release["binary_asset"]
        if not source_path.is_file() or not source_sums_path.is_file() or not binary_path.is_file():
            return ["corresponding-source release archive, checksum, or matching binary asset is missing"]
        if file_sha256(binary_path) != release["binary_sha256"]:
            issues.append("local binary asset does not match the pinned release SHA-256 in SOURCE_INPUTS.json")
        sum_lines = source_sums_path.read_text(encoding="utf-8").splitlines()
        if len(sum_lines) != 1:
            return issues + ["source checksum file must contain exactly one SHA-256 entry"]
        sum_match = re.fullmatch(r"([0-9a-fA-F]{64})\s+(.+?)\s*", sum_lines[0])
        if not sum_match or sum_match.group(2) != source_path.name:
            return issues + ["source checksum file is malformed or names a different asset"]
        actual_source_hash = file_sha256(source_path)
        if actual_source_hash != sum_match.group(1).lower():
            issues.append("source release archive SHA-256 does not match its adjacent checksum file")

        prefix = source_path.name.removesuffix(".tar.gz")
        with tarfile.open(source_path, "r:gz") as archive:
            members = {member.name: member for member in archive.getmembers() if member.isfile()}
            required = {
                f"{prefix}/SOURCE_MANIFEST.yaml",
                f"{prefix}/SHA256SUMS",
                f"{prefix}/LICENSE",
                f"{prefix}/THIRD_PARTY_COMPONENTS.yaml",
            }
            missing = sorted(required - set(members))
            if missing:
                issues.append("source asset is missing required files: " + ", ".join(missing))
            for name in members:
                relative = name.removeprefix(prefix + "/")
                parts = Path(relative).parts
                if name.startswith("/") or ".." in parts or "private" in parts or "build.tempd" in parts or ".tempd" in relative:
                    issues.append(f"unsafe or temporary path in source asset: {name}")
            manifest_member = members.get(f"{prefix}/SOURCE_MANIFEST.yaml")
            if manifest_member is None:
                return issues
            manifest_stream = archive.extractfile(manifest_member)
            if manifest_stream is None:
                return issues + ["cannot read SOURCE_MANIFEST.yaml from source asset"]
            manifest = json.loads(manifest_stream.read().decode("utf-8"))
            if manifest.get("release_tag") != release["tag"] or manifest.get("release_version") != release["version"]:
                issues.append("source manifest tag/version does not match SOURCE_INPUTS.json")
            if manifest.get("binary_asset", {}).get("sha256") != file_sha256(binary_path):
                issues.append("source manifest does not identify the exact local binary archive")

            internal_member = members.get(f"{prefix}/SHA256SUMS")
            if internal_member is None:
                return issues
            internal_stream = archive.extractfile(internal_member)
            if internal_stream is None:
                return issues + ["cannot read internal SHA256SUMS from source asset"]
            records = internal_stream.read().decode("utf-8").splitlines()
            seen: set[str] = set()
            observed_hashes: dict[str, str] = {}
            for line in records:
                match = re.fullmatch(r"([0-9a-fA-F]{64})\s+(.+?)\s*", line)
                if not match:
                    issues.append(f"malformed internal source checksum: {line}")
                    continue
                relative = match.group(2)
                if relative in seen:
                    issues.append(f"duplicate internal source checksum path: {relative}")
                    continue
                seen.add(relative)
                member = members.get(f"{prefix}/{relative}")
                if member is None:
                    issues.append(f"internal source checksum references missing file: {relative}")
                    continue
                stream = archive.extractfile(member)
                if stream is None:
                    issues.append(f"cannot read source file: {relative}")
                    continue
                digest = hashlib.sha256()
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
                if digest.hexdigest() != match.group(1).lower():
                    issues.append(f"internal source SHA-256 mismatch: {relative}")
                observed_hashes[relative] = digest.hexdigest()
            payload_records = manifest.get("payload_files", [])
            expected_payloads: dict[str, str] = {}
            for record in payload_records:
                relative = record.get("path")
                expected = record.get("sha256", "").lower()
                if not isinstance(relative, str) or not re.fullmatch(r"[0-9a-f]{64}", expected):
                    issues.append("SOURCE_MANIFEST.yaml contains a malformed payload record")
                    continue
                if relative in expected_payloads:
                    issues.append(f"duplicate manifest payload path: {relative}")
                expected_payloads[relative] = expected
                if observed_hashes.get(relative) != expected:
                    issues.append(f"manifest payload checksum mismatch: {relative}")
            # Internal SHA256SUMS also covers the manifest itself.
            expected_sum_paths = set(expected_payloads) | {"SOURCE_MANIFEST.yaml"}
            if seen != expected_sum_paths:
                missing = sorted(expected_sum_paths - seen)
                unexpected = sorted(seen - expected_sum_paths)
                issues.append(f"internal checksum paths differ from manifest (missing={missing}, unexpected={unexpected})")
            if len(payload_records) != manifest.get("payload_file_count", -1):
                issues.append("SOURCE_MANIFEST.yaml payload_file_count does not match its payload_files list")
            for record in manifest.get("upstream_archives", []):
                relative = f"source-inputs/{record.get('package')}/{record.get('filename')}"
                if observed_hashes.get(relative) != record.get("sha256"):
                    issues.append(f"upstream source input is missing or its SHA-256 differs from manifest: {relative}")
    except (OSError, KeyError, ValueError, json.JSONDecodeError, tarfile.TarError) as exc:
        issues.append(f"cannot validate corresponding-source asset: {exc}")
    return issues


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-corresponding-sources", action="store_true", help="require and verify the matching source release asset")
    args = parser.parse_args()
    issues: list[str] = []
    for path in ROOT.rglob("*"):
        relative = path.relative_to(ROOT)
        # These root-only directories contain release outputs or deployment
        # state. package.sh excludes them and validates the finished archive.
        if relative.parts and relative.parts[0] in LOCAL_ONLY_ROOTS:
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
    if args.require_corresponding_sources:
        issues.extend(check_corresponding_sources())
    if issues:
        for issue in issues:
            print(f"FAIL: {issue}", file=sys.stderr)
        return 1
    suffix = "; corresponding-source archive and checksums verified" if args.require_corresponding_sources else ""
    print("PASS: publication tree has no deployment credentials, private keys or known local identifiers; base root account is locked" + suffix + ".")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

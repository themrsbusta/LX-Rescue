#!/usr/bin/env python3
"""Verify and package the exact source inputs for an LX-Rescue release.

This does not compile any component. It reads pinned Alpine APKBUILD files,
checks their local recipe files and source hashes, downloads only missing
upstream source archives, and creates a deterministic source release archive.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path, PurePosixPath


ROOT = Path(__file__).resolve().parent.parent
INPUTS_PATH = ROOT / "licenses/corresponding/SOURCE_INPUTS.json"

COPY_PATHS = (
    "README.md",
    "LICENSE",
    "THIRD_PARTY_NOTICES.md",
    "THIRD_PARTY_COMPONENTS.yaml",
    "SOURCE_DISTRIBUTION.md",
    "ARCHITECTURE.md",
    "CHANGELOG.md",
    "VALIDATION.md",
    "VALIDATION-0.2.0.md",
    "VALIDATION-0.2.1.md",
    "VALIDATION-0.1.2.md",
    "VALIDATION-0.1.1.md",
    "VALIDATION-0.1.0.md",
    "docs",
    "board/lx-rescue",
    "configs",
    "deployment",
    "pxe",
    "scripts",
    "licenses/README.md",
    "licenses/alpine-packages.tsv",
    "licenses/alpine-source-refs.tsv",
    "licenses/alpine-network-driver-inventory.tsv",
    "licenses/firmware-licenses.tsv",
    "licenses/firmware-sha256.tsv",
    "licenses/firmware",
    "licenses/kernel",
    "licenses/texts",
    "licenses/corresponding/SOURCE_INPUTS.json",
    "licenses/corresponding/alpine-aports/main",
    "vendor/ipxe/2.0.0",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha512(path: Path) -> str:
    digest = hashlib.sha512()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_apkbuild_sha512(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8")
    match = re.search(r'(?ms)^sha512sums="\n(.*?)\n"', text)
    if not match:
        raise ValueError(f"No sha512sums block in {path}")
    records: dict[str, str] = {}
    for line in match.group(1).splitlines():
        row = re.fullmatch(r"([0-9a-fA-F]{128})\s+(.+?)\s*", line.strip())
        if row:
            name = row.group(2)
            if name in records:
                raise ValueError(f"Duplicate checksum name {name} in {path}")
            records[name] = row.group(1).lower()
    if not records:
        raise ValueError(f"Empty sha512sums block in {path}")
    return records


def verify_recipe_directory(directory: Path) -> dict:
    manifest_path = directory / "APORTS-SOURCE.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for record in manifest.get("files", []):
        path = directory / record["path"]
        if not path.is_file():
            raise ValueError(f"Missing pinned aports file: {path}")
        if record.get("sha256") and sha256(path) != record["sha256"]:
            raise ValueError(f"SHA-256 mismatch for pinned aports file: {path}")
        if record.get("git_blob_sha1"):
            content = path.read_bytes()
            blob = hashlib.sha1(b"blob " + str(len(content)).encode() + b"\0" + content).hexdigest()
            if blob != record["git_blob_sha1"]:
                raise ValueError(f"Git blob mismatch for pinned aports file: {path}")
    return manifest


def safe_relpath(value: str) -> PurePosixPath:
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ValueError(f"Unsafe package path: {value}")
    return path


def download_verified(url: str, target: Path, expected: str, cache: Path) -> Path:
    if not url.startswith("https://"):
        raise ValueError(f"Only HTTPS source URLs are accepted: {url}")
    cached = cache / target.parent.name / target.name
    cached.parent.mkdir(parents=True, exist_ok=True)
    if cached.is_file() and sha512(cached) == expected:
        return cached
    temporary = cached.with_name(cached.name + ".download.tempd")
    temporary.unlink(missing_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": "LX-Rescue-source-packager/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=90) as response, temporary.open("wb") as output:
            shutil.copyfileobj(response, output)
        actual = sha512(temporary)
        if actual != expected:
            raise ValueError(f"SHA-512 mismatch for {url}: {actual} != {expected}")
        temporary.replace(cached)
    finally:
        temporary.unlink(missing_ok=True)
    return cached


def copy_regular_file(source: Path, destination: Path) -> None:
    if source.is_symlink() or not source.is_file():
        raise ValueError(f"Only regular source files may enter the source archive: {source}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    os.chmod(destination, source.stat().st_mode & 0o777)


def copy_path(source: Path, destination: Path) -> None:
    if source.is_file() and not source.is_symlink():
        copy_regular_file(source, destination)
        return
    if not source.is_dir() or source.is_symlink():
        raise ValueError(f"Required source path is unavailable: {source}")
    for item in sorted(source.rglob("*")):
        relative = item.relative_to(source)
        if item.is_symlink():
            raise ValueError(f"Unexpected symlink in source material: {item}")
        if item.is_file():
            copy_regular_file(item, destination / relative)


def payload_records(stage: Path) -> list[dict]:
    records = []
    for path in sorted(p for p in stage.rglob("*") if p.is_file()):
        relative = path.relative_to(stage).as_posix()
        if relative in {"SOURCE_MANIFEST.yaml", "SHA256SUMS"}:
            continue
        records.append({"path": relative, "size_bytes": path.stat().st_size, "sha256": sha256(path)})
    return records


def create_license_indexes(package_root: Path, cache_dir: Path) -> None:
    license_root = package_root / "LICENSES"
    copy_path(ROOT / "LICENSE", license_root / "Panthera-LX-Rescue-MIT.txt")
    copy_path(ROOT / "licenses/texts", license_root / "standard")
    copy_path(ROOT / "licenses/kernel", license_root / "Linux-kernel")
    copy_path(ROOT / "licenses/firmware/text", license_root / "firmware")
    for name in ("COPYING", "COPYING.GPLv2", "COPYING.UBDL"):
        copy_path(ROOT / "vendor/ipxe/2.0.0" / name, license_root / "iPXE" / name)
    dropbear_archive = cache_dir / "dropbear" / "dropbear-2026.91.tar.bz2"
    if not dropbear_archive.is_file():
        raise ValueError(f"Verified Dropbear source archive is unavailable for license indexing: {dropbear_archive}")
    dropbear_license_paths = (
        "dropbear-2026.91/LICENSE",
        "dropbear-2026.91/libtomcrypt/LICENSE",
        "dropbear-2026.91/libtommath/LICENSE",
        "dropbear-2026.91/src/sshpty.c",
        "dropbear-2026.91/src/keyimport.c",
        "dropbear-2026.91/src/curve25519.c",
    )
    with tarfile.open(dropbear_archive, "r:bz2") as source_archive:
        source_names = set(source_archive.getnames())
        for source_name in dropbear_license_paths:
            if source_name not in source_names:
                raise ValueError(f"Expected Dropbear license-bearing source file is absent: {source_name}")
            extracted = source_archive.extractfile(source_name)
            if extracted is None:
                raise ValueError(f"Unable to read Dropbear source notice: {source_name}")
            destination = license_root / "Dropbear" / Path(*PurePosixPath(source_name).parts[1:])
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(extracted.read())
    copyright_index = package_root / "COPYRIGHTS/README.md"
    copyright_index.parent.mkdir(parents=True, exist_ok=True)
    copyright_index.write_text(
        "# Upstream copyright notices\n\n"
        "Third-party source archives in this distribution retain their original file-level copyright notices. "
        "The Linux SPDX identifiers and copyright annotations are in `kernel/`; Alpine recipe and patch provenance "
        "is in `alpine-build-recipes/`; iPXE per-file notices are in its matching source archive; firmware copyright "
        "and redistribution statements are mapped from the pinned `WHENCE` file under `licenses/firmware/`. "
        "Dropbear's bundled LibTomCrypt/LibTomMath licenses and imported sshpty, keyimport and curve25519 notices "
        "are copied to `LICENSES/Dropbear/` from the exact source archive. "
        "See `THIRD_PARTY_COMPONENTS.yaml` for the shipped file paths and component mapping. No upstream holder is "
        "replaced by Panthera Softwares.\n",
        encoding="utf-8",
    )


def write_deterministic_tar(stage: Path, destination: Path, archive_prefix: str) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".tempd")
    with temporary.open("wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0, compresslevel=9) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.GNU_FORMAT) as archive:
            for path in sorted(p for p in stage.rglob("*") if p.is_file()):
                relative = path.relative_to(stage).as_posix()
                info = archive.gettarinfo(str(path), arcname=f"{archive_prefix}/{relative}")
                info.uid = 0
                info.gid = 0
                info.uname = "root"
                info.gname = "root"
                info.mtime = 0
                with path.open("rb") as stream:
                    archive.addfile(info, stream)
    temporary.replace(destination)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary-asset", type=Path)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "dist")
    parser.add_argument("--cache-dir", type=Path, default=ROOT.parent / "LX-Rescue-source-cache.tempd")
    args = parser.parse_args()

    inputs = json.loads(INPUTS_PATH.read_text(encoding="utf-8"))
    release = inputs["release"]
    release_version = release["version"]
    release_tag = release["tag"]
    binary = (args.binary_asset or (ROOT / "dist" / release["binary_asset"])).resolve()
    if not binary.is_file():
        raise SystemExit(f"Release binary asset is required for source correspondence validation: {binary}")
    binary_hash = sha256(binary)
    if binary_hash != release["binary_sha256"]:
        raise SystemExit(f"Release binary SHA-256 mismatch: {binary_hash} != {release['binary_sha256']}")

    packages = inputs["required_packages"]
    recipe_root = ROOT / inputs["recipes_root"]
    recipe_manifests: dict[str, dict] = {}
    checksums: dict[str, dict[str, str]] = {}
    for package in packages:
        directory = recipe_root / package
        if not directory.is_dir():
            raise SystemExit(f"Required pinned source recipe is missing: {directory}")
        recipe_manifests[package] = verify_recipe_directory(directory)
        checksums[package] = parse_apkbuild_sha512(directory / "APKBUILD")

    remote_by_key = {}
    for item in inputs["remote_sources"]:
        key = (item["package"], item["name"])
        if key in remote_by_key:
            raise SystemExit(f"Duplicate remote source entry: {key}")
        remote_by_key[key] = item

    stage_parent = ROOT.parent
    stage = Path(tempfile.mkdtemp(prefix="source-stage-", suffix=".tempd", dir=stage_parent))
    source_asset = release["source_asset"]
    source_sums = release["source_checksums"]
    archive_prefix = source_asset.removesuffix(".tar.gz")
    package_root = stage / archive_prefix
    try:
        for relative in COPY_PATHS:
            copy_path(ROOT / relative, package_root / relative)

        source_records = []
        for package in packages:
            directory = recipe_root / package
            source_prefix = f"alpine-build-recipes/main/{package}"
            for (source_package, name), item in sorted(remote_by_key.items()):
                if source_package != package:
                    continue
                if name not in checksums[package]:
                    raise SystemExit(f"Source is not declared in pinned APKBUILD: {package}/{name}")
                expected = checksums[package][name]
                downloaded = download_verified(
                    item["url"], ROOT / "unused" / package / name, expected, args.cache_dir.resolve()
                )
                destination = package_root / "source-inputs" / package / name
                copy_regular_file(downloaded, destination)
                source_records.append({
                    "package": package,
                    "filename": name,
                    "upstream_url": item["url"],
                    "sha512_from_pinned_apkbuild": expected,
                    "sha256": sha256(destination),
                })

            accounted = set()
            for name, expected in checksums[package].items():
                local = directory / name
                if local.is_file():
                    actual = sha512(local)
                    if actual != expected:
                        raise SystemExit(f"SHA-512 mismatch for pinned recipe file {package}/{name}: {actual} != {expected}")
                    accounted.add(name)
                elif (package, name) in remote_by_key:
                    accounted.add(name)
                else:
                    raise SystemExit(f"No local file or verified URL for APKBUILD source: {package}/{name}")
            extra = [name for pkg, name in remote_by_key if pkg == package and name not in checksums[package]]
            if extra:
                raise SystemExit(f"Unused remote source entries in {package}: {', '.join(extra)}")

            copy_path(directory, package_root / source_prefix)

        create_license_indexes(package_root, args.cache_dir.resolve())

        for package, name in remote_by_key:
            if package not in packages:
                raise SystemExit(f"Remote source package is not listed as required: {package}/{name}")

        ipxe_sums = ROOT / "vendor/ipxe/2.0.0/SHA256SUMS"
        for line in ipxe_sums.read_text(encoding="utf-8").splitlines():
            match = re.fullmatch(r"([0-9a-fA-F]{64})\s+(.+?)\s*", line)
            if not match:
                raise SystemExit(f"Malformed iPXE checksum line: {line}")
            relative = safe_relpath(match.group(2))
            source = ROOT / "vendor/ipxe/2.0.0" / Path(*relative.parts)
            if not source.is_file() or sha256(source) != match.group(1).lower():
                raise SystemExit(f"iPXE source/binary checksum mismatch: {relative}")

        records = payload_records(package_root)
        manifest = {
            "schema_version": 1,
            "project": "LX-Rescue",
            "release_tag": release_tag,
            "release_version": release_version,
            "architecture": "x86_64",
            "distribution_scope": f"Corresponding source and build materials for the unchanged public {release_tag} artifacts.",
            "binary_asset": {"filename": binary.name, "sha256": binary_hash},
            "compilation_performed": False,
            "alpine_aports_components": [
                {
                    "package": package,
                    "commit": recipe_manifests[package]["commit"],
                    "path": recipe_manifests[package]["path"],
                    "files": recipe_manifests[package]["files"],
                }
                for package in packages
            ],
            "upstream_archives": source_records,
            "payload_file_count": len(records),
            "payload_files": records,
            "notes": [
                "The Linux input is linux-6.18.tar.xz plus patch-6.18.60.patch.xz; there is no upstream linux-6.18.60.tar.xz archive.",
                "The effective kernel configuration is configs/alpine-kernel.config and was byte-compared with boot/config-6.18.60-0-lts from the signed Alpine 3.24.4 x86_64 netboot archive.",
                "Alpine APKBUILD recipes, all local source files, patches and kernel configurations are included and validated against the pinned aports commit manifests.",
                "The exact upstream iPXE source snapshot, license files and deployed BIOS/UEFI binaries are included; their SHA-256 values are checked against vendor/ipxe/2.0.0/SHA256SUMS.",
                "The source files are not asserted to reproduce the original binaries byte-for-byte; no component was rebuilt for this package.",
            ],
        }
        manifest_path = package_root / "SOURCE_MANIFEST.yaml"
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        sum_lines = []
        for path in sorted(p for p in package_root.rglob("*") if p.is_file() and p.relative_to(package_root).as_posix() != "SHA256SUMS"):
            sum_lines.append(f"{sha256(path)}  {path.relative_to(package_root).as_posix()}")
        (package_root / "SHA256SUMS").write_text("\n".join(sum_lines) + "\n", encoding="utf-8")

        output_dir = args.output_dir.resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
        archive_path = output_dir / source_asset
        write_deterministic_tar(package_root, archive_path, archive_prefix)
        archive_hash = sha256(archive_path)
        checksum_path = output_dir / source_sums
        checksum_path.write_text(f"{archive_hash}  {source_asset}\n", encoding="utf-8")
        print(f"Created {archive_path}")
        print(f"SHA-256 {archive_hash}")
        print(f"Created {checksum_path}")
        print(f"Verified {len(packages)} pinned Alpine recipes, {len(source_records)} upstream source inputs, and iPXE checksums.")
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, json.JSONDecodeError, tarfile.TarError) as error:
        print(f"source packaging failed: {error}", file=sys.stderr)
        raise SystemExit(1)

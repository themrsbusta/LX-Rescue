#!/usr/bin/env python3
"""Record signed Alpine package metadata and selected firmware in the source tree."""

from __future__ import annotations

import argparse
import hashlib
import tarfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
MINIROOTFS = ROOT / "vendor/alpine/alpine-minirootfs-3.24.4-x86_64.tar.gz"
PACKAGES = ROOT / "vendor/alpine/packages"


def parse_records(text: str, name_key: str, version_key: str, license_key: str, url_key: str):
    records = []
    for block in text.split("\n\n"):
        fields = {}
        for line in block.splitlines():
            if " = " in line:
                key, value = line.split(" = ", 1)
                fields.setdefault(key, []).append(value)
            elif len(line) > 2 and line[1] == ":":
                fields.setdefault(line[0], []).append(line[2:])
        if name_key in fields:
            records.append({
                "name": fields[name_key][0],
                "version": fields.get(version_key, ["unknown"])[0],
                "license": fields.get(license_key, ["not specified"])[0],
                "url": fields.get(url_key, [""])[0],
                "origin": fields.get("origin", fields.get("o", [""]))[0],
                "commit": fields.get("commit", fields.get("c", [""]))[0],
            })
    return records


def package_info(apk: Path):
    with tarfile.open(apk, "r:gz") as archive:
        member = next((entry for entry in archive.getmembers() if entry.name.endswith(".PKGINFO")), None)
        if member is None:
            raise RuntimeError(f"APK has no .PKGINFO: {apk.name}")
        data = archive.extractfile(member)
        if data is None:
            raise RuntimeError(f"Cannot read .PKGINFO: {apk.name}")
        return parse_records(data.read().decode("utf-8", "replace"), "pkgname", "pkgver", "license", "url")[0]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rootfs", type=Path, required=True, help="assembled rootfs before /lib/apk is removed")
    args = parser.parse_args()
    rootfs = args.rootfs.resolve()
    installed_db = rootfs / "lib/apk/db/installed"
    if not installed_db.is_file():
        raise SystemExit(f"Alpine installed-package database is unavailable: {installed_db}")

    packages = parse_records(installed_db.read_text(encoding="utf-8", errors="replace"), "P", "V", "L", "U")
    if not packages:
        raise SystemExit("No Alpine installed packages were found")
    package_rows = ["Package\tVersion\tLicense expression\tUpstream URL\tSource artifact\tSource artifact SHA-256"]
    apk_artifacts = {}
    for apk in PACKAGES.glob("*.apk"):
        metadata = package_info(apk)
        apk_artifacts[(metadata["name"], metadata["version"])] = (apk.name, sha256(apk), metadata)
    by_name = {}
    for row in packages:
        by_name[row["name"]] = row
    source_rows = [
        "Component\tVersion\tLicense expression\tAlpine source origin\tAports source commit\tPinned aports tree\tUpstream source/project"
    ]
    for row in sorted(by_name.values(), key=lambda item: item["name"]):
        artifact = apk_artifacts.get((row["name"], row["version"]))
        if artifact is None:
            source_info = row
            artifact_name, artifact_hash = "alpine-minirootfs-3.24.4-x86_64.tar.gz", sha256(MINIROOTFS)
        else:
            artifact_name, artifact_hash, source_info = artifact
        package_rows.append("\t".join((row["name"], row["version"], row["license"], row["url"], artifact_name, artifact_hash)))
        origin = source_info.get("origin") or row.get("origin", "")
        commit = source_info.get("commit") or row.get("commit", "")
        if origin and commit:
            source_rows.append("\t".join((
                row["name"], row["version"], row["license"], origin, commit,
                f"https://gitlab.alpinelinux.org/alpine/aports/-/tree/{commit}", row["url"],
            )))
    (ROOT / "licenses/alpine-packages.tsv").write_text("\n".join(package_rows) + "\n", encoding="utf-8")
    fixture = package_info(PACKAGES / "busybox-static-1.37.0-r31.apk")
    source_rows.append("\t".join((
        fixture["name"] + " (test fixture; not distributed)", fixture["version"], fixture["license"], fixture["origin"], fixture["commit"],
        f"https://gitlab.alpinelinux.org/alpine/aports/-/tree/{fixture['commit']}", fixture["url"],
    )))
    source_rows.extend((
        "linux-lts\t6.18.60-r0 (kernel release 6.18.60-0-lts)\tGPL-2.0-only\tlinux-lts\t105b835acd9971b9770fb61f5a1ddcc133c180dc\thttps://gitlab.alpinelinux.org/alpine/aports/-/tree/105b835acd9971b9770fb61f5a1ddcc133c180dc\thttps://cdn.kernel.org/pub/linux/kernel/v6.x/linux-6.18.tar.xz plus patch-6.18.60.patch.xz",
        "linux-firmware\t20260519-r0\tcustom (per-file WHENCE notices)\tlinux-firmware\t0d703a66341886130fe4e46c51cd4f161d8b96b8\thttps://gitlab.alpinelinux.org/alpine/aports/-/tree/0d703a66341886130fe4e46c51cd4f161d8b96b8\thttps://gitlab.com/kernel-firmware/linux-firmware/-/tree/20260519",
    ))
    (ROOT / "licenses/alpine-source-refs.tsv").write_text("\n".join(source_rows) + "\n", encoding="utf-8")

    firmware_root = rootfs / "lib/firmware"
    firmware_rows = ["Relative path\tBytes\tSHA-256"]
    if firmware_root.is_dir():
        for path in sorted(firmware_root.rglob("*")):
            if path.is_file():
                firmware_rows.append("\t".join((path.relative_to(firmware_root).as_posix(), str(path.stat().st_size), sha256(path))))
    (ROOT / "licenses/firmware-sha256.tsv").write_text("\n".join(firmware_rows) + "\n", encoding="utf-8")

    release_dirs = sorted((rootfs / "lib/modules").glob("*"))
    release = release_dirs[0].name if release_dirs else "unknown"
    print(f"Recorded {len(packages)} installed Alpine packages and {len(firmware_rows) - 1} selected firmware files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

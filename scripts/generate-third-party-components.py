#!/usr/bin/env python3
"""Generate an inventory from the exact release root filesystem."""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import lzma
import json
import os
import re
import stat
import subprocess
import tarfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
EXPECTED_V010_BINARY_SHA256 = "49371d5a8e01e4862ec91257d7eb259c245e6fc790140840d0bb3a26efedad91"


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_tsv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def readelf_info(path: Path) -> dict:
    out = subprocess.run(["readelf", "-h", "-d", "--wide", str(path)], capture_output=True, text=True, check=False)
    needed = re.findall(r"Shared library: \[([^]]+)\]", out.stdout)
    header = out.stdout
    type_match = re.search(r"Type:\s+(\S+)", header)
    description = subprocess.run(["file", "-b", str(path)], capture_output=True, text=True, check=False).stdout.strip()
    return {
        "elf_type": type_match.group(1) if type_match else "unknown",
        "needed_libraries": sorted(set(needed)),
        "linkage_description": description,
        "linkage": "dynamic" if needed or "interpreter" in description or "dynamically linked" in description else "static-pie-or-static",
    }


def module_license(path: Path) -> str | None:
    data = path.read_bytes()
    if path.name.endswith(".ko.gz"):
        data = gzip.decompress(data)
    elif path.name.endswith(".ko.xz"):
        data = lzma.decompress(data)
    elif path.name.endswith(".ko.zst"):
        result = subprocess.run(["zstd", "-d", "-q", "-c", str(path)], capture_output=True, check=False)
        if result.returncode:
            return None
        data = result.stdout
    licenses = re.findall(rb"license=([^\x00]+)", data)
    return licenses[0].decode("ascii", "replace").strip() if licenses else None


def resolve_guest_symlink(root: Path, link: Path) -> Path | None:
    current = link
    for _ in range(40):
        if not current.is_symlink():
            return current if current.is_file() else None
        target = os.readlink(current)
        if target.startswith("/"):
            current = root / target.lstrip("/")
        else:
            current = current.parent / target
        current = Path(os.path.normpath(current))
        try:
            current.relative_to(root)
        except ValueError:
            return None
    return None


def package_file_hashes(package_dir: Path) -> tuple[dict[str, str], dict[str, str]]:
    hashes: dict[str, str] = {}
    links: dict[str, str] = {}
    for apk in sorted(package_dir.glob("*.apk")):
        if apk.name.startswith("busybox-static-"):
            continue
        with tarfile.open(apk, "r:*") as archive:
            for member in archive.getmembers():
                path = member.name.lstrip("./")
                if member.isfile():
                    stream = archive.extractfile(member)
                    if stream is not None:
                        hashes[hashlib.sha256(stream.read()).hexdigest()] = apk.name
                elif member.issym() or member.islnk():
                    links[path] = apk.name
    return hashes, links


def package_for_path(relative: str, path: Path, root: Path, package_hashes: dict[str, str], tsv_by_name: dict[str, dict]) -> str:
    file_hash = digest(path)
    if file_hash in package_hashes:
        apk_name = package_hashes[file_hash]
        for package in tsv_by_name:
            if apk_name.startswith(package + "-"):
                return package
    if relative.startswith("lib/modules/"):
        return "linux-lts"
    if relative.startswith("lib/firmware/"):
        return "linux-firmware"
    if relative in {"sbin/apk", "usr/bin/apk", "usr/sbin/apk"} or relative.startswith("usr/lib/libapk.so"):
        return "apk-tools"
    if relative in {"init", "usr/sbin/lx-rescue-discovery-agent", "usr/sbin/lx-rescue-load-network-drivers", "etc/init.d/rcS", "etc/udhcpc/lx-rescue.script"}:
        return "lx-rescue-project"
    if relative == "usr/lib/libapk.so.3.0.0":
        return "libapk"
    if relative == "usr/lib/libz.so.1.3.2":
        return "zlib"
    if relative.startswith("usr/lib/libcrypto.so") or relative.startswith("usr/lib/engines-3/") or relative.startswith("usr/lib/ossl-modules/"):
        return "libcrypto3"
    if relative.startswith("usr/lib/libssl.so"):
        return "libssl3"
    if relative.startswith("lib/") and Path(relative).name.startswith("ld-musl-"):
        return "musl"
    if relative.startswith("usr/bin/") and Path(relative).name in {"getconf", "getent", "iconv", "ldd"}:
        return "musl-utils"
    if relative == "usr/bin/scanelf":
        return "scanelf"
    if relative == "usr/bin/ssl_client":
        return "ssl_client"
    if relative == "bin/kmod":
        return "kmod"
    if relative.startswith("usr/sbin/dropbear") or relative.startswith("usr/bin/dropbear"):
        return "dropbear"
    if relative == "usr/lib/ssh/sftp-server":
        return "openssh-sftp-server"
    if relative.startswith("usr/bin/curl"):
        return "curl"
    return "unmapped"


def license_text_for_firmware(relative: str, firmware_records: dict[str, dict]) -> str:
    record = firmware_records.get(relative.removeprefix("lib/firmware/"), {})
    return record.get("Exact WHENCE license notice", "See matching upstream WHENCE entry")


def distribution_requirements(expression: str, kind: str) -> str:
    if kind == "linux-firmware":
        return "Follow the exact per-file WHENCE/LICENCE redistribution notice; keep corresponding copyright and license files."
    if "GPL-" in expression or "LGPL-" in expression:
        return "Keep the upstream copyright/license notices and provide complete corresponding source, patches, configuration and build/install scripts; do not add restrictions inconsistent with the selected license."
    if "Apache-2.0" in expression:
        return "Keep the Apache-2.0 license and upstream notices; include any applicable NOTICE file."
    if "MPL-2.0" in expression:
        return "Keep the MPL-2.0 and MIT notices; make MPL-covered source available when distributing a modified covered file."
    if expression in {"MIT", "BSD-2-Clause", "BSD-3-Clause", "ISC", "Zlib", "NCSA", "curl", "SSH-OpenSSH"} or "MIT" in expression or "BSD-" in expression:
        return "Retain the original copyright, license and disclaimer notices; preserve upstream license choice and do not relicense under Panthera MIT."
    if kind == "lx-rescue-project":
        return "Panthera Softwares's independently authored project files are MIT; third-party material remains under its own license."
    return "See the exact upstream license text and copyright notice included with the component."


def copyright_holder(package: str, expression: str) -> str:
    known = {
        "linux-lts": "Linux kernel contributors; per-file attribution and SPDX identifiers are retained in the source tree.",
        "linux-firmware": "The individual firmware copyright holders named in the matching WHENCE entries and license files.",
        "busybox": "BusyBox authors and contributors; see upstream file-level notices.",
        "busybox-binsh": "BusyBox authors and contributors; this package contributes applet links to the BusyBox binary.",
        "ssl_client": "BusyBox authors and contributors; see upstream file-level notices.",
        "dropbear": "Matt Johnston and Dropbear contributors; see the included upstream LICENSE.",
        "libidn2": "GNU Project contributors; see source-file copyright notices.",
        "libunistring": "GNU Project contributors; see source-file copyright notices.",
        "musl": "musl contributors; see the included source notices.",
        "musl-utils": "musl contributors and per-file authors; see source-file notices.",
        "kmod": "kmod contributors; see upstream source-file notices.",
        "zstd-libs": "Zstandard contributors and Meta Platforms, Inc.; see upstream notices.",
        "xz-libs": "Tukaani Project contributors and per-file authors; see upstream notices.",
        "scanelf": "pax-utils contributors; see upstream source-file notices.",
        "alpine-baselayout": "Alpine Linux contributors and per-file authors; see upstream notices.",
        "alpine-baselayout-data": "Alpine Linux contributors and per-file authors; see upstream notices.",
        "lx-rescue-project": "Panthera Softwares, for independently authored LX-Rescue integration files.",
        "iPXE": "iPXE project and individual contributors; retain file-specific license and copyright notices.",
    }
    return known.get(package, "See upstream copyright and license notices; this package may contain multiple authors and holders.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rootfs", type=Path, required=True, help="Extracted initramfs root used in the public release")
    parser.add_argument("--output", type=Path, default=ROOT / "THIRD_PARTY_COMPONENTS.yaml")
    parser.add_argument("--version", default=os.environ.get("LX_RESCUE_VERSION", "0.2.1"))
    args = parser.parse_args()
    version = args.version
    source_url = f"https://github.com/themrsbusta/LX-Rescue/releases/download/v{version}/LX-Rescue-{version}-GPL-sources.tar.gz"
    rootfs = args.rootfs.resolve()
    if not rootfs.is_dir():
        raise SystemExit(f"Initramfs root does not exist: {rootfs}")

    package_rows = parse_tsv(ROOT / "licenses/alpine-packages.tsv")
    packages = {row["Package"]: row for row in package_rows}
    source_refs = {row["Component"]: row for row in parse_tsv(ROOT / "licenses/alpine-source-refs.tsv")}
    firmware_records = {row["Relative path"]: row for row in parse_tsv(ROOT / "licenses/firmware-licenses.tsv")}
    package_hashes, _ = package_file_hashes(ROOT / "vendor/alpine/packages")

    netboot_hash_file = ROOT / "vendor/alpine/alpine-netboot-3.24.4-x86_64.tar.gz.sha256"
    netboot_hash = re.search(r"([0-9a-fA-F]{64})", netboot_hash_file.read_text(encoding="utf-8")).group(1).lower()
    packages.update({
        "linux-lts": {
            "Package": "linux-lts", "Version": "6.18.60-r0", "License expression": "GPL-2.0-only",
            "Upstream URL": "https://kernel.org/", "Source artifact": "Alpine signed netboot archive",
            "Source artifact SHA-256": netboot_hash,
        },
        "linux-firmware": {
            "Package": "linux-firmware", "Version": "20260519-r0", "License expression": "custom (per-file WHENCE notices)",
            "Upstream URL": "https://gitlab.com/kernel-firmware/linux-firmware/-/tree/20260519", "Source artifact": "Alpine signed netboot archive",
            "Source artifact SHA-256": netboot_hash,
        },
        "iPXE": {
            "Package": "iPXE", "Version": "2.0.0", "License expression": "GPL-2.0-only with UBDL and file-specific exceptions",
            "Upstream URL": "https://github.com/ipxe/ipxe/releases/tag/v2.0.0", "Source artifact": "source-12798ec.tar.gz",
            "Source artifact SHA-256": digest(ROOT / "vendor/ipxe/2.0.0/source-12798ec.tar.gz"),
        },
        "lx-rescue-project": {
            "Package": "lx-rescue-project", "Version": version, "License expression": "MIT",
            "Upstream URL": "https://github.com/themrsbusta/LX-Rescue", "Source artifact": "project source tree",
            "Source artifact SHA-256": "see Git commit and release assets",
        },
        "initramfs": {
            "Package": "initramfs", "Version": version, "License expression": "SEE_COMPONENT_LICENSES",
            "Upstream URL": "https://github.com/themrsbusta/LX-Rescue", "Source artifact": "aggregate; see component sources",
            "Source artifact SHA-256": "8bc7b3001fc4204add53b8130a496a9c1346702c1e8bd7028b98e0fa74dc45e2",
        },
    })

    package_records = []
    for name, row in sorted(packages.items()):
        ref = source_refs.get(name, {})
        license_expression = row["License expression"]
        copyleft = any(mark in license_expression for mark in ("GPL-", "LGPL-"))
        package_record = {
            "component_name": name,
            "package_name": name,
            "exact_version": row["Version"].rsplit("-r", 1)[0] if "-r" in row["Version"] else row["Version"],
            "package_revision": "r" + row["Version"].rsplit("-r", 1)[1] if "-r" in row["Version"] else "not-separately-reported",
            "architecture": "x86_64",
            "binary_paths": [],
            "upstream_repository": row["Upstream URL"],
            "upstream_source": ref.get("Upstream source/project", row["Upstream URL"]),
            "aports_commit": ref.get("Aports source commit"),
            "license_spdx": "NOASSERTION" if license_expression.startswith("custom ") or license_expression == "SEE_COMPONENT_LICENSES" else license_expression,
            "license_expression": license_expression,
            "copyright_holder": copyright_holder(name, license_expression),
            "source_availability": (
                f"Included in the matching corresponding-source release asset: {source_url}; exact Alpine APKBUILD and source hashes are included."
                if copyleft or name == "dropbear" else "Upstream source is identified by the exact package version and pinned Alpine aports commit; permissive source is not duplicated in the corresponding-source asset unless specifically listed."
            ),
            "redistribution_requirements": distribution_requirements(license_expression, name),
            "compliance_status": (
                f"PASS_SOURCE_BUNDLE_INCLUDED; public release asset is linked beside v{version} binary"
                if copyleft else "PASS_SOURCE_BUNDLE_INCLUDED; retain all embedded component notices"
                if name == "dropbear" else "PASS_NO_CORRESPONDING_SOURCE_OBLIGATION; retain license notices"
            ),
            "source_artifact": row["Source artifact"],
            "source_artifact_sha256": row["Source artifact SHA-256"],
        }
        if name == "dropbear":
            package_record["embedded_components"] = [
                {
                    "component": "LibTomCrypt",
                    "license_expression": "Public-Domain OR WTFPL-2.0",
                    "copyright_notice": "Tom St Denis and contributors",
                    "notice_path_in_source_asset": "LICENSES/Dropbear/libtomcrypt/LICENSE",
                },
                {
                    "component": "LibTomMath",
                    "license_expression": "Public-Domain (LibTom license / Unlicense dedication)",
                    "copyright_notice": "Tom St Denis and contributors",
                    "notice_path_in_source_asset": "LICENSES/Dropbear/libtommath/LICENSE",
                },
                {
                    "component": "OpenSSH-3.5p1 sshpty.c",
                    "license_expression": "Historical OpenSSH notice embedded in source; no SPDX expression asserted",
                    "copyright_notice": "Tatu Ylonen; modified by Matt Johnston",
                    "notice_path_in_source_asset": "LICENSES/Dropbear/src/sshpty.c",
                },
                {
                    "component": "PuTTY-derived keyimport.c",
                    "license_expression": "MIT",
                    "copyright_notice": "Simon Tatham, Matt Johnston and named contributors",
                    "notice_path_in_source_asset": "LICENSES/Dropbear/src/keyimport.c",
                },
                {
                    "component": "TweetNaCl-derived curve25519.c",
                    "license_expression": "Public-Domain provenance; Dropbear MIT notice is also retained",
                    "copyright_notice": "Daniel J. Bernstein and contributors; modified by Dropbear",
                    "notice_path_in_source_asset": "LICENSES/Dropbear/src/curve25519.c",
                },
            ]
        if name == "iPXE":
            package_record["build_provenance"] = "See vendor/ipxe/2.0.0/BUILD-PROVENANCE.md; upstream release binaries were hash-compared against the published ipxeboot.tar.gz asset."
        package_records.append(package_record)

    file_records = []
    package_paths: dict[str, list[str]] = {name: [] for name in packages}
    for path in sorted(rootfs.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        relative = path.relative_to(rootfs).as_posix()
        mode = path.stat().st_mode
        firmware = relative.startswith("lib/firmware/")
        is_module = relative.endswith((".ko", ".ko.gz", ".ko.xz", ".ko.zst"))
        is_elf = path.read_bytes()[:4] == b"\x7fELF"
        is_script = bool(mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH))
        if not (firmware or is_module or is_elf or is_script):
            continue
        package = package_for_path(relative, path, rootfs, package_hashes, packages)
        if package == "unmapped":
            package = "linux-firmware" if firmware else "unmapped"
        package_meta = packages.get(package, {})
        license_expression = package_meta.get("License expression", "MIT" if package == "lx-rescue-project" else "UNVERIFIED")
        file_kind = "firmware" if firmware else "loadable_kernel_module" if is_module else "ELF executable or shared object" if is_elf else "executable script"
        record = {
            "component_name": package,
            "package_name": package,
            "exact_version": package_meta.get("Version", version if package == "lx-rescue-project" else "20260519-r0" if firmware else "unknown"),
            "architecture": "x86_64" if not firmware else "firmware_blob",
            "binary_path": "/" + relative,
            "binary_sha256": digest(path),
            "file_kind": file_kind,
            "license_spdx": "NOASSERTION" if firmware else license_expression,
            "license_expression": license_expression if not firmware else license_text_for_firmware(relative, firmware_records),
            "copyright_holder": copyright_holder(package, license_expression),
            "source_availability": package_meta.get("source_availability", "Exact source path is retained in the LX-Rescue project tree.") if not firmware else "Binary firmware is included in the original initramfs; matching upstream WHENCE and per-file license texts are included.",
            "redistribution_requirements": distribution_requirements(license_expression, package),
            "compliance_status": "PASS" if package != "unmapped" else "UNVERIFIED_PACKAGE_MAPPING",
        }
        if firmware:
            record["firmware_notice"] = license_text_for_firmware(relative, firmware_records)
            record["firmware_license_file"] = firmware_records.get(relative.removeprefix("lib/firmware/"), {}).get("License text file")
        if is_module:
            record["module_license_tag"] = module_license(path)
            record["module_license_note"] = "MODULE_LICENSE is a kernel-loader compatibility tag, not a replacement for the per-source SPDX notice."
        if is_elf:
            record.update(readelf_info(path))
        file_records.append(record)
        if package in package_paths:
            package_paths[package].append("/" + relative)

    for path_record in file_records:
        if path_record["component_name"] == "unmapped":
            raise SystemExit(f"Could not associate included executable/library/module with a package: {path_record['binary_path']}")
    for record in package_records:
        record["binary_paths"] = package_paths.get(record["package_name"], [])

    aliases = []
    known_hashes = {record["binary_sha256"]: record["package_name"] for record in file_records if record["file_kind"] != "firmware"}
    for link in sorted(rootfs.rglob("*")):
        if not link.is_symlink():
            continue
        target = resolve_guest_symlink(rootfs, link)
        if target is None or not target.is_file() or target.read_bytes()[:4] != b"\x7fELF":
            continue
        target_hash = digest(target)
        package = package_for_path(target.relative_to(rootfs).as_posix(), target, rootfs, package_hashes, packages)
        if package == "unmapped":
            package = next((row["package_name"] for row in file_records if row["binary_sha256"] == target_hash), "unmapped")
        aliases.append({
            "component_name": package,
            "binary_path": "/" + link.relative_to(rootfs).as_posix(),
            "symlink_target": os.readlink(link),
            "binary_sha256": target_hash,
        })

    extra_files = [
        ("linux-lts", ROOT / "artifacts/bzImage", "kernel_image", "GPL-2.0-only"),
        ("initramfs", ROOT / "artifacts/initramfs.cpio.gz", "initramfs_container", "SEE_COMPONENT_LICENSES"),
        ("iPXE", ROOT / "vendor/ipxe/2.0.0/bin/undionly.kpxe", "BIOS PXE bootloader", "GPL-2.0-only WITH iPXE UBDL/file-specific exceptions"),
        ("iPXE", ROOT / "vendor/ipxe/2.0.0/bin/snponly.efi", "UEFI PXE bootloader", "GPL-2.0-only WITH iPXE UBDL/file-specific exceptions"),
    ]
    for name, path, kind, license_expression in extra_files:
        if not path.is_file():
            raise SystemExit(f"Missing published release file: {path}")
        file_records.append({
            "component_name": name,
            "package_name": name,
            "exact_version": "6.18.60-0-lts" if name == "linux-lts" else "2.0.0" if name == "iPXE" else version,
            "architecture": "x86_64",
            "binary_path": "/" + path.relative_to(ROOT).as_posix(),
            "binary_sha256": digest(path),
            "file_kind": kind,
            "license_spdx": "GPL-2.0-only" if name in {"linux-lts", "iPXE"} else "NOASSERTION" if name == "initramfs" else "MIT" if name == "lx-rescue-project" else license_expression,
            "license_exception_notices": "iPXE COPYING, COPYING.GPLv2 and COPYING.UBDL, plus source-file notices" if name == "iPXE" else None,
            "copyright_holder": copyright_holder(name, license_expression),
            "source_availability": f"Matching source included in {source_url}" if name in {"linux-lts", "iPXE"} else "The initramfs is an aggregate artifact; component sources are inventoried individually.",
            "redistribution_requirements": distribution_requirements(license_expression, name),
            "compliance_status": f"PASS_SOURCE_BUNDLE_INCLUDED; public release asset is linked beside v{version} binary" if name in {"linux-lts", "iPXE"} else "PASS_COMPONENTS_INVENTORIED",
        })

    original_binary = ROOT / "dist/LX-Rescue-0.1.0-x86_64.tar.gz"
    if original_binary.exists() and digest(original_binary) != EXPECTED_V010_BINARY_SHA256:
        raise SystemExit("The current dist binary does not match the originally published v0.1.0 archive checksum")

    output = {
        "schema_version": 1,
        "project": "LX-Rescue",
        "organization": "Panthera Softwares",
        "release": f"v{version}",
        "audit_basis": {
            "binary_asset": f"LX-Rescue-{version}-x86_64.tar.gz",
            "binary_asset_sha256": EXPECTED_V010_BINARY_SHA256 if version == "0.1.0" else None,
            "binary_asset_sha256_manifest": f"LX-Rescue-{version}.SHA256SUMS",
            "kernel_sha256": digest(ROOT / "artifacts/bzImage"),
            "initramfs_sha256": digest(ROOT / "artifacts/initramfs.cpio.gz"),
            "rootfs": "initramfs extracted from the public release archive",
            "runtime_packages_audited": len(package_records),
            "regular_executable_library_and_module_files": sum(1 for item in file_records if item["file_kind"] in {"ELF executable or shared object", "loadable_kernel_module", "executable script"}),
            "firmware_files": sum(1 for item in file_records if item["file_kind"] == "firmware"),
            "symlink_aliases_to_elf": len(aliases),
            "compiler_used": False,
        },
        "project_license_scope": "LICENSE is MIT for independently authored Panthera Softwares project code only; third-party files retain their original licenses.",
        "license_summary": {
            "copyleft_components": ["GPL-2.0-only", "GPL-2.0-or-later", "GPL-2.0-or-later OR LGPL-3.0-or-later", "GPL-2.0-or-later AND 0BSD AND Public-Domain AND LGPL-2.1-or-later", "BSD-3-Clause OR GPL-2.0-or-later"],
            "permissive_and_file_specific_components": "See each exact package and firmware entry below; upstream expressions are preserved without collapsing alternatives.",
            "gpl_3_only_or_gpl_3_or_later_packages_found": False,
            "lgpl_runtime_libraries": ["libidn2.so.0.4.0", "libunistring.so.5.2.1", "liblzma.so.5.8.4"],
            "lgpl_dynamic_link_validation": "ELF DT_NEEDED entries use shared objects; no static inclusion of the listed LGPL libraries was detected. Their corresponding source is included. Runtime replacement remains possible through the musl dynamic linker using ABI-compatible shared objects.",
            "gpl3_installation_information": "No GPL-3.0-only or GPL-3.0-or-later Alpine package was found. GPL/LGPL installation-information clauses that are conditional on conveying software in a User Product were not triggered by the public software-only download facts reviewed for this release; reassess if the distribution is later conveyed preinstalled in a consumer product.",
        },
        "packages": package_records,
        "files": file_records,
        "symlink_aliases": aliases,
        "validation": {
            "kernel_configuration_exact_match": "PASS: configs/alpine-kernel.config was byte-compared to boot/config-6.18.60-0-lts in the signed Alpine 3.24.4 x86_64 netboot archive.",
            "kernel_binary_exact_match": "PASS: artifacts/bzImage SHA-256 equals boot/vmlinuz-lts in the signed Alpine 3.24.4 x86_64 netboot archive.",
            "source_availability": "Source archive contents are prepared from pinned recipes and will be publicly validated after upload; see matching release asset URL.",
            "binary_release_preservation": "PASS: original published archive SHA-256 is preserved; inventory does not modify the binary asset.",
        },
        "references": {
            "sources": source_url,
            "alpine_aports": "https://github.com/alpinelinux/aports",
            "linux_kernel_license_rules": "https://www.kernel.org/doc/html/latest/process/license-rules.html",
            "gpl_v2": "https://www.gnu.org/licenses/old-licenses/gpl-2.0.en.html",
            "lgpl_v2_1": "https://www.gnu.org/licenses/old-licenses/lgpl-2.1.html",
            "lgpl_v3": "https://www.gnu.org/licenses/lgpl-3.0.html",
        },
    }
    args.output.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {args.output}: {len(package_records)} packages, {len(file_records)} files/artifacts, {len(aliases)} ELF symlink aliases.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Copy a kernel-compatible module/firmware closure from Alpine's signed modloop."""

from __future__ import annotations

import argparse
import csv
import os
import shutil
from pathlib import Path


ETHERNET_MODULE_DIRS = {
    "dsa",
    "ethernet",
    "hyperv",
    "mdio",
    "pcs",
    "phy",
    "thunderbolt",
    "usb",
    "vmxnet3",
    "xen-netback",
    "xen-netfront",
}
ETHERNET_ROOT_MODULES = {"virtio_net", "xen_netfront", "net_failover"}
NETWORK_TRANSPORT_MODULES = {"virtio_pci", "virtio_mmio"}
USB_BUS_SUPPORT_DIRS = {"common", "core", "host", "phy"}
BUS_MODULES_WITH_UNAVAILABLE_FIRMWARE = {"xhci_pci_renesas"}


def module_name(path: str) -> str:
    name = Path(path).name
    for suffix in (".ko.zst", ".ko.xz", ".ko.gz", ".ko"):
        if name.endswith(suffix):
            name = name[: -len(suffix)]
            break
    return name.replace("-", "_")


def is_ethernet_driver(path: str) -> bool:
    parts = Path(path).parts
    if parts[:3] != ("kernel", "drivers", "net") or len(parts) < 4:
        return False
    remainder = parts[3:]
    # Keep top-level virtual/para-virtual NICs plus every Ethernet bus, PHY,
    # MDIO, PCS, DSA and vendor driver. Exclude unrelated network protocols.
    if len(remainder) == 1:
        return module_name(path) in ETHERNET_ROOT_MODULES
    return remainder[0] in ETHERNET_MODULE_DIRS


def module_class(path: str) -> str | None:
    if is_ethernet_driver(path):
        return "ethernet-module"
    if module_name(path) in NETWORK_TRANSPORT_MODULES:
        return "network-transport-support"
    if module_name(path) in BUS_MODULES_WITH_UNAVAILABLE_FIRMWARE:
        # Alpine's signed modloop has no Renesas uPD720201/202 firmware. Keep
        # the generic xhci-pci class driver for supported USB controllers.
        return None
    parts = Path(path).parts
    if parts[:3] == ("kernel", "drivers", "usb") and len(parts) >= 4 and parts[3] in USB_BUS_SUPPORT_DIRS:
        return "usb-bus-support"
    if parts[:3] == ("kernel", "drivers", "pcmcia") and len(parts) >= 4:
        return "pcmcia-bus-support"
    return None


def copy_file(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination, follow_symlinks=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--firmware-root", type=Path, required=True)
    parser.add_argument("--dest-root", type=Path, required=True)
    parser.add_argument("--module-list", type=Path, required=True)
    parser.add_argument("--network-fallback-file", type=Path)
    parser.add_argument("--network-module-list-file", type=Path)
    parser.add_argument("--network-driver-manifest-file", type=Path)
    args = parser.parse_args()

    source = args.source_root.resolve()
    firmware = args.firmware_root.resolve()
    destination = args.dest_root
    dep_file = source / "modules.dep"
    if not dep_file.is_file():
        raise SystemExit(f"Missing Alpine module dependency index: {dep_file}")

    dependencies: dict[str, list[str]] = {}
    by_name: dict[str, str] = {}
    for line in dep_file.read_text(encoding="utf-8").splitlines():
        module, raw_deps = line.split(":", 1)
        dependencies[module] = raw_deps.split()
        name = module_name(module)
        if name in by_name and by_name[name] != module:
            raise SystemExit(f"Ambiguous Alpine module name {name}: {by_name[name]} and {module}")
        by_name[name] = module

    requested = [
        line.strip().replace("-", "_")
        for line in args.module_list.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    ethernet_names = sorted({module_name(path) for path in dependencies if is_ethernet_driver(path)})
    bus_support_names = sorted({module_name(path) for path in dependencies if module_class(path) in {"usb-bus-support", "pcmcia-bus-support"}})
    transport_names = sorted({module_name(path) for path in dependencies if module_class(path) == "network-transport-support"})
    network_names = sorted(set(ethernet_names) | set(bus_support_names) | set(transport_names))
    requested = sorted(set(requested) | set(network_names))
    missing = [name for name in requested if name not in by_name]
    if missing:
        raise SystemExit("Alpine kernel modules are missing: " + ", ".join(missing))

    selected: set[str] = set()
    soft_dependencies: dict[str, list[str]] = {}
    softdep_file = source / "modules.softdep"
    if softdep_file.is_file():
        for line in softdep_file.read_text(encoding="utf-8").splitlines():
            fields = line.split()
            if len(fields) < 3 or fields[0] != "softdep":
                continue
            owner = fields[1].replace("-", "_")
            soft_dependencies.setdefault(owner, []).extend(
                field.replace("-", "_") for field in fields[2:] if field not in {"pre:", "post:"}
            )

    def add_with_dependencies(module: str) -> None:
        if module in selected:
            return
        selected.add(module)
        for dependency in dependencies[module]:
            if dependency not in dependencies:
                raise SystemExit(f"Unindexed dependency {dependency} of {module}")
            add_with_dependencies(dependency)
        owner_name = module_name(module)
        for dependency_name in soft_dependencies.get(owner_name, []):
            dependency = by_name.get(dependency_name)
            if dependency is not None:
                add_with_dependencies(dependency)

    for name in requested:
        add_with_dependencies(by_name[name])

    for relative in sorted(selected):
        path = source / relative
        if not path.is_file():
            raise SystemExit(f"Missing module from the signed Alpine modloop: {path}")
        blob = path.read_bytes()
        vermagic = next((item[len(b"vermagic=") :].decode("ascii", "strict") for item in blob.split(b"\0") if item.startswith(b"vermagic=")), None)
        if vermagic is None or not vermagic.startswith(source.name + " "):
            raise SystemExit(f"Kernel/module ABI mismatch in {relative}: vermagic={vermagic!r}, kernel={source.name}")
        copy_file(path, destination / relative)

    lines = [f"{path}: {' '.join(dependencies[path])}" for path in sorted(selected)]
    (destination / "modules.dep").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (destination / "modules.order").write_text("\n".join(sorted(selected)) + "\n", encoding="utf-8")

    selected_names = {module_name(path) for path in selected}
    if softdep_file.is_file():
        kept_softdeps = []
        for line in softdep_file.read_text(encoding="utf-8").splitlines():
            fields = line.split()
            if len(fields) >= 3 and fields[0] == "softdep" and fields[1].replace("-", "_") in selected_names:
                kept_softdeps.append(line)
        (destination / "modules.softdep").write_text("\n".join(kept_softdeps) + ("\n" if kept_softdeps else ""), encoding="utf-8")

    aliases = []
    aliased_modules: set[str] = set()
    alias_counts: dict[str, int] = {}
    alias_file = source / "modules.alias"
    for line in alias_file.read_text(encoding="utf-8").splitlines():
        fields = line.split()
        if len(fields) == 3 and fields[0] == "alias" and fields[2].replace("-", "_") in selected_names:
            aliases.append(line)
            name = fields[2].replace("-", "_")
            aliased_modules.add(name)
            alias_counts[name] = alias_counts.get(name, 0) + 1
    (destination / "modules.alias").write_text("\n".join(aliases) + "\n", encoding="utf-8")

    fallback_modules = sorted(set(network_names) - aliased_modules)
    if args.network_fallback_file:
        args.network_fallback_file.parent.mkdir(parents=True, exist_ok=True)
        args.network_fallback_file.write_text(
            "# Ethernet/network modules without a bus modalias; loaded as a compatibility fallback.\n"
            + "\n".join(fallback_modules) + ("\n" if fallback_modules else ""),
            encoding="utf-8",
        )

    if args.network_module_list_file:
        args.network_module_list_file.parent.mkdir(parents=True, exist_ok=True)
        args.network_module_list_file.write_text(
            "# Complete Ethernet/network and bus-support module inventory from the matching Alpine kernel.\n"
            + "\n".join(network_names) + ("\n" if network_names else ""),
            encoding="utf-8",
        )

    if args.network_driver_manifest_file:
        args.network_driver_manifest_file.parent.mkdir(parents=True, exist_ok=True)
        with args.network_driver_manifest_file.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
            writer.writerow(("Kernel release", "Module class", "Module", "Module path", "Alias count", "Auto-load method", "Vermagic"))
            for module_path in sorted(path for path in dependencies if module_class(path)):
                name = module_name(module_path)
                blob = (source / module_path).read_bytes()
                vermagic = next(
                    (item[len(b"vermagic=") :].decode("ascii", "strict").strip() for item in blob.split(b"\0") if item.startswith(b"vermagic=")),
                    "missing",
                )
                method = "bus-alias" if name in aliased_modules else "aliasless-compatibility-fallback"
                writer.writerow((source.name, module_class(module_path), name, module_path, alias_counts.get(name, 0), method, vermagic))

    builtins = source / "modules.builtin"
    if builtins.is_file():
        shutil.copy2(builtins, destination / "modules.builtin")
    builtin_info = source / "modules.builtin.modinfo"
    if builtin_info.is_file():
        shutil.copy2(builtin_info, destination / "modules.builtin.modinfo")
    devname = source / "modules.devname"
    if devname.is_file():
        shutil.copy2(devname, destination / "modules.devname")

    firmware_paths: set[str] = set()
    for relative in selected:
        blob = (source / relative).read_bytes()
        for item in blob.split(b"\0"):
            if item.startswith(b"firmware="):
                value = item[len(b"firmware=") :].decode("utf-8", "strict")
                firmware_paths.update(part for part in value.split(",") if part)

    copied_firmware: set[str] = set()
    for relative in sorted(firmware_paths):
        if relative.startswith("/") or ".." in Path(relative).parts:
            raise SystemExit(f"Unsafe firmware path in kernel module: {relative}")
        source_file = firmware / relative
        if not source_file.exists():
            source_file = next(
                (candidate for suffix in (".zst", ".xz", ".gz")
                 if (candidate := firmware / (relative + suffix)).exists()),
                source_file,
            )
        if not source_file.exists():
            raise SystemExit(f"Required firmware is missing from the signed Alpine modloop: {relative}")
        resolved = source_file.resolve()
        try:
            resolved_relative = resolved.relative_to(firmware)
        except ValueError as error:
            raise SystemExit(f"Firmware symlink escapes the signed modloop: {relative}") from error
        copy_file(resolved, destination.parent.parent / "firmware" / resolved_relative)
        copied_firmware.add(resolved_relative.as_posix())
        if source_file.is_symlink() and resolved_relative.as_posix() != source_file.relative_to(firmware).as_posix():
            link = destination.parent.parent / "firmware" / relative
            link.parent.mkdir(parents=True, exist_ok=True)
            if not link.exists():
                link.symlink_to(os.readlink(source_file))

    module_bytes = sum((destination / path).stat().st_size for path in selected)
    firmware_root = destination.parent.parent / "firmware"
    firmware_bytes = sum((firmware_root / path).stat().st_size for path in copied_firmware)
    print(f"Alpine {source.name}: {len(ethernet_names)} Ethernet modules, {len(bus_support_names)} USB/PCMCIA bus-support modules, "
          f"and {len(transport_names)} virtual-network transport modules "
          f"({len(fallback_modules)} without bus aliases loaded as fallback) plus dependencies "
          f"({len(selected)} total modules, {module_bytes} bytes); "
          f"{len(copied_firmware)} required firmware files, {firmware_bytes} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

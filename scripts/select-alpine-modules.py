#!/usr/bin/env python3
"""Copy a kernel-compatible module/firmware closure from Alpine's signed modloop."""

from __future__ import annotations

import argparse
import os
import shutil
from pathlib import Path


def module_name(path: str) -> str:
    name = Path(path).name
    for suffix in (".ko.zst", ".ko.xz", ".ko.gz", ".ko"):
        if name.endswith(suffix):
            name = name[: -len(suffix)]
            break
    return name.replace("-", "_")


def copy_file(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination, follow_symlinks=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--firmware-root", type=Path, required=True)
    parser.add_argument("--dest-root", type=Path, required=True)
    parser.add_argument("--module-list", type=Path, required=True)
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
        by_name[module_name(module)] = module

    requested = [
        line.strip().replace("-", "_")
        for line in args.module_list.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    missing = [name for name in requested if name not in by_name]
    if missing:
        raise SystemExit("Alpine kernel modules are missing: " + ", ".join(missing))

    selected: set[str] = set()

    def add_with_dependencies(module: str) -> None:
        if module in selected:
            return
        selected.add(module)
        for dependency in dependencies[module]:
            if dependency not in dependencies:
                raise SystemExit(f"Unindexed dependency {dependency} of {module}")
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
    aliases = []
    alias_file = source / "modules.alias"
    for line in alias_file.read_text(encoding="utf-8").splitlines():
        fields = line.split()
        if len(fields) == 3 and fields[0] == "alias" and fields[2].replace("-", "_") in selected_names:
            aliases.append(line)
    (destination / "modules.alias").write_text("\n".join(aliases) + "\n", encoding="utf-8")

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
    print(f"Alpine {source.name}: {len(selected)} modules, {module_bytes} bytes; "
          f"{len(copied_firmware)} firmware files, {firmware_bytes} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Map selected Alpine firmware to the exact notices in its pinned WHENCE."""

from __future__ import annotations

import argparse
import csv
import hashlib
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
DEFAULT_WHENCE = ROOT / "licenses/firmware/linux-firmware-20260519-WHENCE"
DEFAULT_LICENSE_DIR = ROOT / "licenses/firmware/text"
DEFAULT_OUTPUT = ROOT / "licenses/firmware-licenses.tsv"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def whence_records(path: Path) -> dict[str, str]:
    records: dict[str, str] = {}
    contents = path.read_text(encoding="utf-8", errors="replace")
    for block in re.split(r"(?m)^-{10,}\s*$", contents):
        notices = re.findall(r"(?m)^(?:Licence|License):\s*(.+?)\s*$", block)
        if not notices:
            continue
        notice = "; ".join(notices)
        for line in block.splitlines():
            match = re.match(r"^(?:File|Link):\s+(\S+)", line)
            if match:
                records[match.group(1)] = notice
    return records


def license_texts(notice: str, license_dir: Path) -> str:
    names = re.findall(r"(?i)\bSee\s+([A-Za-z0-9_.-]+)\s+for details", notice)
    if not names:
        return "WHENCE only; no separate license filename referenced"

    available = {path.name.casefold(): path.name for path in license_dir.iterdir() if path.is_file()}
    result = []
    for name in names:
        actual = available.get(name.casefold())
        if actual is None:
            raise SystemExit(f"Missing referenced firmware license text: {name} ({notice})")
        result.append(f"licenses/firmware/text/{actual}")
    return "; ".join(dict.fromkeys(result))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rootfs", type=Path, required=True, help="Assembled initramfs root")
    parser.add_argument("--whence", type=Path, default=DEFAULT_WHENCE)
    parser.add_argument("--license-dir", type=Path, default=DEFAULT_LICENSE_DIR)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    firmware_root = args.rootfs.resolve() / "lib/firmware"
    if not firmware_root.is_dir():
        raise SystemExit(f"Initramfs has no selected firmware directory: {firmware_root}")
    records = whence_records(args.whence)
    rows = []
    missing = []
    for path in sorted(firmware_root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        relative = path.relative_to(firmware_root).as_posix()
        candidates = [relative]
        for suffix in (".zst", ".xz", ".gz"):
            if relative.endswith(suffix):
                candidates.append(relative[: -len(suffix)])
        matched = next(((name, records[name]) for name in candidates if name in records), None)
        if matched is None:
            missing.append(relative)
            continue
        _, notice = matched
        rows.append((relative, path.stat().st_size, sha256(path), notice, license_texts(notice, args.license_dir)))

    if missing:
        raise SystemExit("Selected firmware has no pinned WHENCE notice: " + ", ".join(missing))
    if not rows:
        raise SystemExit("No regular firmware files were found in the initramfs")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(("Relative path", "Bytes", "SHA-256", "Exact WHENCE license notice", "License text file"))
        writer.writerows(rows)
    print(f"Mapped {len(rows)} selected firmware files to exact entries in {args.whence.name}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

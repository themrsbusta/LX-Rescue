#!/usr/bin/env python3
"""Gzip selected prebuilt kernel modules for a smaller RAM footprint."""

from __future__ import annotations

import argparse
import gzip
import os
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("module_root", type=Path)
    args = parser.parse_args()
    root = args.module_root.resolve()
    if not root.is_dir():
        raise SystemExit(f"Kernel module directory does not exist: {root}")

    count = 0
    original_bytes = 0
    compressed_bytes = 0
    for module in sorted(root.rglob("*.ko")):
        original = module.read_bytes()
        packed = gzip.compress(original, compresslevel=1, mtime=0)
        if len(packed) >= len(original):
            original_bytes += len(original)
            compressed_bytes += len(original)
            continue
        destination = module.with_name(module.name + ".gz")
        destination.write_bytes(packed)
        os.chmod(destination, module.stat().st_mode & 0o777)
        module.unlink()
        count += 1
        original_bytes += len(original)
        compressed_bytes += len(packed)

    print(f"Gzip-compressed {count} prebuilt kernel modules: {original_bytes} to {compressed_bytes} bytes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

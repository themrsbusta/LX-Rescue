#!/usr/bin/env python3
"""Unprivileged 256 MiB QEMU smoke test for the prebuilt AMD PCnet driver."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
KERNEL = ROOT / "artifacts/bzImage"
INITRAMFS = ROOT / "artifacts/initramfs.cpio.gz"
QEMU = shutil.which("qemu-system-x86_64")


def main() -> int:
    if not QEMU or not KERNEL.is_file() or not INITRAMFS.is_file():
        raise SystemExit("QEMU, artifacts/bzImage and artifacts/initramfs.cpio.gz are required")

    with tempfile.TemporaryDirectory(prefix="lx-pcnet-qemu-") as temporary:
        serial_log = Path(temporary) / "serial.log"
        command = [
            QEMU,
            "-machine", "pc,accel=tcg",
            "-m", "256M",
            "-smp", "1",
            "-nodefaults",
            "-nographic",
            "-monitor", "none",
            "-serial", f"file:{serial_log}",
            "-netdev", "user,id=net0",
            "-device", "pcnet,netdev=net0,mac=52:54:00:12:34:56",
            "-kernel", str(KERNEL),
            "-initrd", str(INITRAMFS),
            "-append", "console=ttyS0 rdinit=/init lxrescue.server=127.0.0.1 lxrescue.port=9",
        ]
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        deadline = time.monotonic() + 60
        output = ""
        try:
            while time.monotonic() < deadline and process.poll() is None:
                output = serial_log.read_text(encoding="utf-8", errors="replace") if serial_log.exists() else ""
                if "lease of 10.0.2." in output:
                    break
                time.sleep(0.25)
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)

        if serial_log.exists():
            output = serial_log.read_text(encoding="utf-8", errors="replace")
        if "PCnet/PCI" not in output or "pcnet32" not in output.lower():
            raise SystemExit("QEMU did not bind the AMD PCnet device to pcnet32")
        if "LX-Rescue DHCP requested on eth0" not in output:
            raise SystemExit("LX-Rescue did not select the PCnet interface for automatic DHCP")
        lease = next((line.strip() for line in output.splitlines() if "lease of 10.0.2." in line), None)
        if not lease:
            details = process.stderr.read() if process.stderr else ""
            raise SystemExit(f"QEMU PCnet did not obtain a DHCP lease. QEMU output: {details[-1000:]}")

        print(f"PASS: AMD PCnet PCI 1022:2000 bound to pcnet32 and obtained DHCP in 256 MiB QEMU ({lease}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

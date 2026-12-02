#!/usr/bin/env python3
"""Boot several prebuilt Ethernet drivers at 256 MiB and validate DHCP/SSH."""

from __future__ import annotations

import os
import pexpect
import secrets
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
ARTIFACTS = Path(os.environ.get("LX_RESCUE_ARTIFACT_DIR", ROOT / "artifacts"))
KERNEL = ARTIFACTS / "bzImage"
INITRAMFS = ARTIFACTS / "initramfs.cpio.gz"
QEMU = shutil.which("qemu-system-x86_64")
MATRIX = (
    ("pcnet", "pcnet32", "1022d00002000"),
    ("e1000", "e1000", "8086d0000100e"),
    ("e1000e", "e1000e", "8086d000010d3"),
    ("igb", "igb", "8086d000010c9"),
    ("rtl8139", "8139cp", "10ecd00008139"),
    ("ne2k_pci", "ne2k_pci", "10ecd00008029"),
    ("virtio-net-pci", "virtio_net", "1af4"),
    ("vmxnet3", "vmxnet3", "15ad"),
    ("usb-net", "cdc_ether", "usb:v0525pA4A2"),
)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def remote_ssh(port: int, password: str, command: str, timeout: int = 30) -> str:
    args = [
        "ssh", "-T", "-p", str(port),
        "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null",
        "-o", "GlobalKnownHostsFile=/dev/null",
        "-o", "PreferredAuthentications=password",
        "-o", "PubkeyAuthentication=no",
        "-o", "ConnectTimeout=3",
        "-o", "LogLevel=ERROR",
        "root@127.0.0.1", command,
    ]
    child = pexpect.spawn("ssh", args[1:], encoding="utf-8", timeout=timeout, echo=False)
    try:
        match = child.expect([r"(?i)password:", r"(?i)permission denied", pexpect.EOF, pexpect.TIMEOUT])
        if match != 0:
            raise RuntimeError("SSH did not request the deployment test password")
        child.sendline(password)
        child.expect(pexpect.EOF)
        output = (child.before or "").replace("\r\n", "\n").replace("\r", "\n")
        child.close()
        if child.exitstatus != 0:
            raise RuntimeError(f"Remote SSH command failed: {output[-700:]}")
        return output
    except pexpect.TIMEOUT as error:
        child.close(force=True)
        raise RuntimeError("SSH connection or remote command timed out") from error


def main() -> int:
    if not QEMU or not KERNEL.is_file() or not INITRAMFS.is_file():
        raise SystemExit("QEMU and the selected kernel/initramfs artifacts are required")

    temporary_parent = Path(os.environ.get("LX_RESCUE_TEST_TEMP_DIR", ROOT / "tests"))
    temporary_parent.mkdir(parents=True, exist_ok=True)
    password = secrets.token_urlsafe(24)
    with tempfile.TemporaryDirectory(prefix="lx-network-matrix-", dir=temporary_parent) as temporary:
        directory = Path(temporary)
        password_file = directory / "root-password"
        password_file.write_text(password + "\n", encoding="ascii")
        password_file.chmod(0o600)
        ca_key = directory / "test-ca.key"
        ca_cert = directory / "test-ca.pem"
        subprocess.run([
            "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
            "-keyout", str(ca_key), "-out", str(ca_cert), "-subj", "/CN=LX-Rescue QEMU test CA",
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        test_image = directory / "initramfs-test.cpio.gz"
        subprocess.run([
            "python3", str(ROOT / "scripts/initramfs-image.py"), "personalize",
            "--input", str(INITRAMFS), "--output", str(test_image),
            "--password-file", str(password_file), "--ca-file", str(ca_cert),
        ], check=True, stdout=subprocess.DEVNULL)

        for model, module, pci_fragment in MATRIX:
            port = free_port()
            serial_log = directory / f"{model}.serial.log"
            command = [
                QEMU,
                "-machine", "pc,accel=kvm:tcg",
                "-m", "256M",
                "-smp", "1",
                "-nodefaults",
                "-nographic",
                "-monitor", "none",
                "-serial", f"file:{serial_log}",
                "-netdev", f"user,id=net0,hostfwd=tcp:127.0.0.1:{port}-:22",
                "-kernel", str(KERNEL),
                "-initrd", str(test_image),
                "-append", "console=ttyS0 rdinit=/init",
            ]
            if model == "usb-net":
                command.extend(["-device", "qemu-xhci,id=usb-controller"])
            command.extend(["-device", f"{model},netdev=net0,mac=52:54:00:12:34:56"])
            process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
            output = ""
            try:
                deadline = time.monotonic() + 90
                while time.monotonic() < deadline and process.poll() is None:
                    output = serial_log.read_text(encoding="utf-8", errors="replace") if serial_log.exists() else ""
                    if "LX-Rescue SSH ready:" in output and "lease of 10.0.2." in output:
                        break
                    time.sleep(0.25)
                if process.poll() is not None:
                    detail = process.stderr.read() if process.stderr else ""
                    raise RuntimeError(f"QEMU exited for {model}: {detail[-900:]}")
                output = serial_log.read_text(encoding="utf-8", errors="replace") if serial_log.exists() else ""
                if "LX-Rescue SSH ready:" not in output or "lease of 10.0.2." not in output:
                    raise RuntimeError(f"{model} did not bring up DHCP and SSH within 90 seconds: {output[-1500:]}")

                remote = remote_ssh(
                    port,
                    password,
                    "printf 'LX_REMOTE_SSH_OK\\n'; id -u; "
                    "for n in /sys/class/net/*; do p=\"$n/device/driver/module\"; "
                    "[ -e \"$p\" ] || continue; basename \"$(readlink -f \"$p\")\"; "
                    "cat \"$n/device/modalias\"; done; "
                    "ip -4 -o addr show; "
                    "if grep -Eq '/dev/(sd|vd|nvme)' /proc/mounts; then exit 9; fi",
                )
                if "LX_REMOTE_SSH_OK" not in remote or "\n0\n" not in remote or module not in remote:
                    raise RuntimeError(f"{model} did not load {module} or provide root SSH: {remote[-1000:]!r}")
                if "10.0.2." not in remote:
                    raise RuntimeError(f"{model} obtained no QEMU DHCP address: {remote[-500:]!r}")
                if pci_fragment.lower() not in remote.lower():
                    raise RuntimeError(f"{model} reported an unexpected device identity: {remote[-1000:]!r}")
                print(f"PASS {model}: 256 MiB, {module} auto-loaded, DHCP assigned, root/password SSH executed commands, no disk mounted.")
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)
                if process.stderr:
                    process.stderr.close()

    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        raise SystemExit(f"FAIL: {error}")

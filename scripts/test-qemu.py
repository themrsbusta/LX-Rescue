#!/usr/bin/env python3
"""PXE, SSH, volatile-storage and hardware smoke tests in QEMU."""

from __future__ import annotations

import os
import argparse
import json
import pexpect
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
KERNEL = ROOT / "artifacts" / "bzImage"
INITRAMFS = ROOT / "artifacts" / "initramfs.cpio.gz"
PASSWORD_FILE = Path(os.environ.get("LX_RESCUE_PASSWORD_FILE", ROOT / "private/ssh-root-password"))
REPORT = ROOT / "reports" / "test-qemu.txt"
ROOTFS_MARKER = ROOT / "build.tempd/alpine-rootfs-active"
HOSTKEY_SERVICE = ROOT / "scripts/lx-rescue-hostkey.py"
HOST_CERT = ROOT / "private/pki/server.crt"
HOST_KEY = ROOT / "private/pki/server.key"
STATIC_APK = ROOT / "vendor/alpine/packages/busybox-static-1.37.0-r31.apk"
TEST_MAC = "52:54:00:12:34:56"
TEST_SERVER_IP = "10.253.254.1"
TEST_GUEST_IP = ""
QEMU = shutil.which("qemu-system-x86_64")
DNSMASQ = shutil.which("dnsmasq")
PXE_BIOS_ROMS = {
    "e1000": Path("/usr/lib/ipxe/qemu/pxe-e1000.rom"),
    "pcnet": Path("/usr/lib/ipxe/qemu/pxe-pcnet.rom"),
}
PXE_UEFI_ROMS = {
    "e1000": Path("/usr/lib/ipxe/qemu/efi-e1000.rom"),
    "pcnet": Path("/usr/lib/ipxe/qemu/efi-pcnet.rom"),
}
UEFI_IPXE = ROOT / "vendor/ipxe/2.0.0/bin/snponly.efi"
BIOS_IPXE = ROOT / "vendor/ipxe/2.0.0/bin/undionly.kpxe"
OVMF_CODE = Path("/usr/share/OVMF/OVMF_CODE_4M.fd")
OVMF_VARS = Path("/usr/share/OVMF/OVMF_VARS_4M.fd")
TEST_TAP_IFACE: str | None = None
TEST_TFTP_ROOT: Path | None = None
SSH_HOST = TEST_GUEST_IP
SSH_HOST_ALIAS = f"lx-rescue-{TEST_MAC}"
TEST_LEASE_FILE: Path | None = None


def record(message: str) -> None:
    line = f"{datetime.now().astimezone().isoformat(timespec='seconds')} {message}"
    print(line, flush=True)
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    with REPORT.open("a", encoding="utf-8") as stream:
        stream.write(line + "\n")


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def known_hosts_token(host: str, port: int) -> str:
    return host if port == 22 else f"[{host}]:{port}"


def setup_test_network(temp: Path, image_service_port: int) -> tuple[list[subprocess.Popen], object]:
    global TEST_TAP_IFACE, TEST_TFTP_ROOT, TEST_LEASE_FILE
    if os.geteuid() != 0:
        raise RuntimeError("The isolated PXE test network requires the existing sudo test invocation")
    if not DNSMASQ:
        raise RuntimeError("Prebuilt dnsmasq is required for isolated BIOS/UEFI PXE validation")
    TEST_TAP_IFACE = f"lxr{os.getpid() % 100000:05d}"
    TEST_TFTP_ROOT = temp / "tftp"
    TEST_LEASE_FILE = temp / "dnsmasq.leases"
    TEST_TFTP_ROOT.mkdir()
    shutil.copy2(BIOS_IPXE, TEST_TFTP_ROOT / "undionly.kpxe")
    shutil.copy2(UEFI_IPXE, TEST_TFTP_ROOT / "snponly.efi")
    subprocess.run(["ip", "tuntap", "add", "dev", TEST_TAP_IFACE, "mode", "tap"], check=True)
    try:
        subprocess.run(["ip", "addr", "add", f"{TEST_SERVER_IP}/24", "dev", TEST_TAP_IFACE], check=True)
        subprocess.run(["ip", "link", "set", "dev", TEST_TAP_IFACE, "up"], check=True)
    except Exception:
        subprocess.run(["ip", "link", "del", "dev", TEST_TAP_IFACE], check=False)
        TEST_TAP_IFACE = None
        raise

    primary_config = temp / "dnsmasq-primary-test.conf"
    primary_log_path = temp / "dnsmasq-primary-test.log"
    primary_config.write_text(
        "\n".join([
            "port=0",
            f"interface={TEST_TAP_IFACE}",
            "bind-interfaces",
            "dhcp-authoritative",
            "dhcp-range=10.253.254.100,10.253.254.150,255.255.255.0,1h",
            f"dhcp-leasefile={TEST_LEASE_FILE}",
            f"dhcp-option=option:router,{TEST_SERVER_IP}",
            "log-dhcp",
            f"log-facility={primary_log_path}",
        ]) + "\n",
        encoding="ascii",
    )
    proxy_config = temp / "dnsmasq-proxy-test.conf"
    proxy_log_path = temp / "dnsmasq-proxy-test.log"
    proxy_config.write_text(
        "\n".join([
            "port=0",
            f"interface={TEST_TAP_IFACE}",
            "bind-interfaces",
            "dhcp-range=10.253.254.0,proxy",
            "dhcp-no-override",
            "dhcp-option=vendor:PXEClient,6,2b",
            "dhcp-userclass=set:ipxe,iPXE",
            "dhcp-match=set:ipxe,175",
            "dhcp-match=set:ipxe,175,19",
            "dhcp-pxe-vendor=PXEClient,HTTPClient:Arch:00016",
            "dhcp-vendorclass=set:uefi-http,HTTPClient:Arch:00016",
            f'pxe-service=tag:uefi-http,x86-64_EFI,"LX-Rescue UEFI HTTP",http://{TEST_SERVER_IP}:{image_service_port}/snponly.efi',
            f"dhcp-boot=tag:uefi-http,http://{TEST_SERVER_IP}:{image_service_port}/snponly.efi",
            "dhcp-option-force=tag:uefi-http,60,HTTPClient",
            'pxe-service=tag:!ipxe,x86PC,"LX-Rescue BIOS",undionly.kpxe',
            'pxe-service=tag:!ipxe,BC_EFI,"LX-Rescue UEFI",snponly.efi',
            'pxe-service=tag:!ipxe,x86-64_EFI,"LX-Rescue UEFI",snponly.efi',
            f"dhcp-boot=tag:ipxe,http://{TEST_SERVER_IP}:{image_service_port}/boot.ipxe,,0.0.0.1",
            "enable-tftp",
            f"tftp-root={TEST_TFTP_ROOT}",
            "log-dhcp",
            f"log-facility={proxy_log_path}",
        ]) + "\n",
        encoding="ascii",
    )
    for config in (primary_config, proxy_config):
        subprocess.run([DNSMASQ, "--test", f"--conf-file={config}"], check=True, capture_output=True, text=True)
    daemons = []
    for config in (primary_config, proxy_config):
        daemons.append(subprocess.Popen(
            [DNSMASQ, "--no-daemon", f"--conf-file={config}"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ))
    time.sleep(0.5)
    failed = [daemon for daemon in daemons if daemon.poll() is not None]
    if failed:
        details = "\n".join(
            path.read_text(errors="replace")[-1000:]
            for path in (primary_log_path, proxy_log_path)
            if path.exists()
        )
        raise RuntimeError(f"Isolated DHCP/proxy dnsmasq failed ({len(failed)} process(es)): {details}")
    return daemons, proxy_log_path.open("a", encoding="utf-8")


def stop_test_network(daemons: list[subprocess.Popen] | None, log) -> None:
    global TEST_TAP_IFACE, TEST_TFTP_ROOT
    for daemon in daemons or []:
        if daemon.poll() is None:
            daemon.terminate()
            try:
                daemon.wait(timeout=5)
            except subprocess.TimeoutExpired:
                daemon.kill()
                daemon.wait(timeout=5)
    if log is not None:
        log.close()
    if TEST_TAP_IFACE:
        subprocess.run(["ip", "link", "del", "dev", TEST_TAP_IFACE], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    TEST_TAP_IFACE = None
    TEST_TFTP_ROOT = None


def expect_password_process(program: str, args: list[str], password: str, timeout: int = 30) -> tuple[int, str]:
    child = pexpect.spawn(program, args, encoding="utf-8", timeout=timeout, env={**os.environ, "LC_ALL": "C"})
    while True:
        try:
            match = child.expect([r"(?i)password:", pexpect.EOF])
        except pexpect.TIMEOUT:
            child.close(force=True)
            raise RuntimeError(f"Timed out waiting for {program} to finish")
        if match == 0:
            child.sendline(password)
            continue
        output = child.before or ""
        child.close()
        status = child.exitstatus if child.exitstatus is not None else 255
        return status, output


def remote(
    port: int,
    command: str,
    password: str,
    check: bool = True,
    timeout: int = 30,
    known_hosts_file: Path | None = None,
) -> str:
    args = [
        "-T", "-p", str(port),
        "-o", "PreferredAuthentications=password",
        "-o", "PubkeyAuthentication=no",
        "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null",
        "-o", "GlobalKnownHostsFile=/dev/null",
        "-o", "LogLevel=ERROR",
        f"root@{SSH_HOST}", command,
    ]
    status, output = expect_password_process("ssh", args, password, timeout)
    if check and status != 0:
        safe_output = output.replace(password, "[redacted]")
        raise RuntimeError(f"SSH command failed ({status}): {command}; output={safe_output[-500:]!r}")
    return output.replace("\r\n", "\n").replace("\r", "\n")


def scp(port: int, source: str, destination: str, password: str) -> None:
    args = [
        "-q", "-P", str(port),
        "-o", "PreferredAuthentications=password",
        "-o", "PubkeyAuthentication=no",
        "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null",
        "-o", "GlobalKnownHostsFile=/dev/null",
        "-o", "LogLevel=ERROR",
        source.replace("root@127.0.0.1:", f"root@{SSH_HOST}:"),
        destination.replace("root@127.0.0.1:", f"root@{SSH_HOST}:"),
    ]
    status, output = expect_password_process("scp", args, password, 40)
    if status != 0:
        safe_output = output.replace(password, "[redacted]")
        raise RuntimeError(f"SCP transfer failed ({status}): {source} -> {destination}; output={safe_output[-500:]!r}")


def wait_for_ssh(port: int, password: str, timeout: int = 90) -> None:
    deadline = time.monotonic() + timeout
    last_error = ""
    while time.monotonic() < deadline:
        try:
            output = remote(port, "echo LX_RESCUE_SSH_READY", password, timeout=6)
            if "LX_RESCUE_SSH_READY" in output:
                return
            last_error = output[-200:]
        except Exception as error:  # Retry until DHCP and Dropbear are up.
            last_error = str(error)
        time.sleep(2)
    raise RuntimeError(f"SSH did not become ready at {SSH_HOST}:{port}: {last_error}")


def build_pxe_tree(
    directory: Path,
    key_service_port: int,
    image_service_port: int,
    console: str = "ttyS0",
    reboot_type: str | None = None,
) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    boot_script = (ROOT / "pxe/boot.ipxe").read_text(encoding="ascii")
    for marker, value in (
        ("@HOST_IP@", TEST_SERVER_IP),
        ("@HTTP_PORT@", str(image_service_port)),
        ("@HOSTKEY_PORT@", str(key_service_port)),
    ):
        boot_script = boot_script.replace(marker, value)
    if "@HOST_" in boot_script or "@HTTP_" in boot_script:
        raise RuntimeError("The rendered test boot script still contains deployment placeholders")
    boot_script = boot_script.replace("console=tty0", f"console={console}")
    if reboot_type:
        boot_script = boot_script.replace("reboot=kbd", f"reboot={reboot_type}")
    base = f"http://{TEST_SERVER_IP}:{image_service_port}/lx-rescue/0.1.0"
    if (
        f"set base {base}" not in boot_script
        or f"lxrescue.server={TEST_SERVER_IP} lxrescue.port={key_service_port}" not in boot_script
        or "kernel ${base}/bzImage" not in boot_script
        or "initrd ${base}/initramfs.cpio.gz" not in boot_script
    ):
        raise RuntimeError("The rendered test boot script has an invalid image or callback address")
    (directory / "boot.ipxe").write_text(boot_script, encoding="ascii")


def launch_qemu(
    temp: Path,
    label: str,
    key_service_port: int,
    image_service_port: int,
    uefi: bool = False,
    storage: bool = False,
    reboot_type: str | None = None,
    nic: str = "e1000",
):
    global SSH_HOST
    if not TEST_TAP_IFACE or not TEST_TFTP_ROOT:
        raise RuntimeError("The isolated PXE test network is not active")
    port = 22
    build_pxe_tree(TEST_TFTP_ROOT, key_service_port, image_service_port, reboot_type=reboot_type)
    serial_log = temp / f"{label}.serial.log"
    stderr_log = temp / f"{label}.qemu.log"
    args = [
        QEMU or "qemu-system-x86_64",
        "-machine", "q35,accel=kvm:tcg" if (uefi or storage) else "pc,accel=kvm:tcg",
        "-m", "256M", "-smp", "1", "-nodefaults", "-nographic", "-monitor", "none",
        "-netdev", f"tap,id=net0,ifname={TEST_TAP_IFACE},script=no,downscript=no",
        "-object", f"filter-dump,id=packetlog{label},netdev=net0,file={temp / (label + '.pcap')}",
        "-device", f"{nic},netdev=net0,mac={TEST_MAC},romfile={PXE_UEFI_ROMS[nic] if uefi else PXE_BIOS_ROMS[nic]},bootindex=1",
        "-device", "virtio-rng-pci",
        "-serial", f"file:{serial_log}",
    ]
    vars_copy = None
    if uefi:
        vars_copy = temp / "OVMF_VARS_4M.fd"
        shutil.copy2(OVMF_VARS, vars_copy)
        args.extend([
            "-drive", f"if=pflash,format=raw,readonly=on,file={OVMF_CODE}",
            "-drive", f"if=pflash,format=raw,file={vars_copy}",
        ])
    if storage:
        args.extend([
            "-device", "ich9-ahci,id=ahci",
            "-drive", f"file={temp / 'sata.img'},format=raw,if=none,id=sata",
            "-device", "ide-hd,drive=sata,bus=ahci.0",
            "-drive", f"file={temp / 'nvme.img'},format=raw,if=none,id=nvme0",
            "-device", "nvme,drive=nvme0,serial=LXNVME0001",
            "-device", "qemu-xhci,id=xhci",
            "-drive", f"file={temp / 'usb.img'},format=raw,if=none,id=usb0",
            "-device", "usb-storage,drive=usb0,bus=xhci.0",
        ])
    stderr = stderr_log.open("w", encoding="utf-8")
    serial = serial_log.open("a", encoding="utf-8")
    process = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=stderr)
    process._lx_stderr = stderr
    process._lx_serial = serial
    process._lx_serial_path = serial_log
    process._lx_stderr_path = stderr_log
    time.sleep(1)
    if process.poll() is not None:
        stderr.flush()
        detail = stderr_log.read_text(errors="replace")[-2000:]
        raise RuntimeError(f"QEMU {label} exited during startup: {detail}")
    process._lx_port = port
    return process


def stop_qemu(process) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
    process._lx_serial.close()
    process._lx_stderr.close()


def prepare_test_discovery(directory: Path) -> Path:
    discovery_dir = directory / "discovery"
    discovery_dir.mkdir(mode=0o700)
    discovery_file = discovery_dir / "clients.json"
    discovery_file.write_text(json.dumps({"schema_version": 1, "clients": {}}) + "\n", encoding="ascii")
    return discovery_file


def wait_for_discovery(discovery_file: Path, mac: str, timeout: int = 90) -> dict:
    deadline = time.monotonic() + timeout
    last_error = ""
    while time.monotonic() < deadline:
        try:
            document = json.loads(discovery_file.read_text(encoding="utf-8"))
            record = document.get("clients", {}).get(mac)
            if isinstance(record, dict) and record.get("callback_count", 0) >= 1:
                return record
            last_error = "callback has not been recorded"
        except (OSError, json.JSONDecodeError) as error:
            last_error = str(error)
        time.sleep(1)
    raise RuntimeError(f"Unknown client did not complete HTTPS discovery: {last_error}")


def wait_for_console_fingerprint(process, timeout: int = 30) -> str:
    pattern = re.compile(r"fingerprint=(SHA256:[A-Za-z0-9+/]{43})")
    return wait_for_console_fingerprint_number(process, 1, timeout)


def wait_for_console_fingerprint_number(process, count: int, timeout: int = 30) -> str:
    deadline = time.monotonic() + timeout
    pattern = re.compile(r"fingerprint=(SHA256:[A-Za-z0-9+/]{43})")
    while time.monotonic() < deadline:
        try:
            text = process._lx_serial_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        matches = pattern.findall(text)
        if len(matches) >= count:
            return matches[count - 1]
        time.sleep(0.5)
    raise RuntimeError(f"Client console did not display SSH fingerprint number {count}")


def prepare_static_tool(directory: Path) -> Path:
    static_bin = directory / "lx-static"
    with tarfile.open(STATIC_APK, "r:gz") as archive:
        member = archive.extractfile("bin/busybox.static")
        if member is None:
            raise RuntimeError("Signed Alpine busybox-static APK has no static executable")
        static_bin.write_bytes(member.read())
    static_bin.chmod(0o755)
    headers = subprocess.run(["readelf", "-l", str(static_bin)], check=True, capture_output=True, text=True).stdout
    if "INTERP" in headers:
        raise RuntimeError("The Alpine static test utility unexpectedly has a dynamic interpreter")
    return static_bin


def prepare_dynamic_tool(directory: Path, rootfs: Path) -> tuple[Path, Path, list[Path]]:
    loader = rootfs / "lib/ld-musl-x86_64.so.1"
    curl = rootfs / "usr/bin/curl"
    libraries_dir = directory / "lib"
    libraries_dir.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [str(loader), "--library-path", f"{rootfs / 'lib'}:{rootfs / 'usr/lib'}", "--list", str(curl)],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    copied: dict[str, Path] = {}
    for line in result.splitlines():
        if "=>" in line:
            name, raw_path = line.split("=>", 1)
            name = name.strip().split()[0]
            raw_path = raw_path.split("(", 1)[0].strip()
        else:
            raw_path = line.strip().split("(", 1)[0].strip()
            name = Path(raw_path).name
        if not raw_path.startswith("/"):
            continue
        source = Path(raw_path)
        if not source.exists() and raw_path.startswith("/lib/ld-musl-"):
            source = rootfs / raw_path.lstrip("/")
        if not source.is_file():
            continue
        target = libraries_dir / name
        shutil.copy2(source, target)
        copied[name] = target
    loader_copy = libraries_dir / "ld-musl-x86_64.so.1"
    if loader_copy.name not in copied:
        shutil.copy2(loader, loader_copy)
        copied[loader_copy.name] = loader_copy
    dynamic_bin = directory / "lx-dynamic-curl"
    shutil.copy2(curl, dynamic_bin)
    dynamic_bin.chmod(0o755)
    return dynamic_bin, loader_copy, list(copied.values())


def prepare_glibc_tool(directory: Path) -> tuple[Path, Path, list[Path]]:
    binary = Path("/bin/true")
    ldd_output = subprocess.run(["ldd", str(binary)], check=True, capture_output=True, text=True).stdout
    dynamic_dir = directory / "glibc"
    dynamic_dir.mkdir(parents=True, exist_ok=True)
    copied: dict[str, Path] = {}
    for line in ldd_output.splitlines():
        match = re.match(r"\s*(\S+)\s+=>\s+(\S+)\s+\(", line)
        if not match or match.group(2) == "not":
            continue
        name, raw_path = match.groups()
        source = Path(raw_path).resolve()
        target = dynamic_dir / name
        shutil.copy2(source, target)
        copied[name] = target
    headers = subprocess.run(["readelf", "-l", str(binary)], check=True, capture_output=True, text=True).stdout
    interpreter_match = re.search(r"Requesting program interpreter: ([^]]+)", headers)
    if not interpreter_match:
        raise RuntimeError("Host test binary is not dynamically linked")
    loader_source = Path(interpreter_match.group(1)).resolve()
    loader_copy = dynamic_dir / loader_source.name
    shutil.copy2(loader_source, loader_copy)
    copied[loader_copy.name] = loader_copy
    dynamic_bin = directory / "glibc-true"
    shutil.copy2(binary, dynamic_bin)
    dynamic_bin.chmod(0o755)
    if not copied:
        raise RuntimeError("Could not collect compatible host glibc dependencies")
    return dynamic_bin, loader_copy, list(copied.values())


def main() -> int:
    global TEST_GUEST_IP, SSH_HOST
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--skip-reboot",
        action="store_true",
        help="run the BIOS, UEFI and storage stages while explicitly marking reboot validation incomplete",
    )
    parser.add_argument("--reboot-only", action="store_true", help="validate a BIOS PXE reboot and exit before other stages")
    parser.add_argument("--reboot-type", choices=("bios", "acpi", "kbd", "triple", "efi", "pci"), help="override the x86 kernel reboot mechanism in the test iPXE script")
    parser.add_argument("--nic", choices=("e1000", "pcnet"), default="e1000", help="QEMU PXE NIC and Linux driver to validate")
    args = parser.parse_args()
    reboot_type = args.reboot_type or "kbd"
    if not QEMU or not KERNEL.is_file() or not INITRAMFS.is_file():
        raise SystemExit("Assemble the Alpine kernel and initramfs before running this test")
    subprocess.run(["sha256sum", "-c", "SHA256SUMS"], cwd=ROOT / "vendor/ipxe/2.0.0", check=True)
    if not PASSWORD_FILE.is_file() or not ROOTFS_MARKER.is_file():
        raise SystemExit("Private SSH password file or assembled Alpine rootfs marker is missing")
    for required in (*PXE_BIOS_ROMS.values(), *PXE_UEFI_ROMS.values(), UEFI_IPXE, OVMF_CODE, OVMF_VARS, STATIC_APK, HOSTKEY_SERVICE, HOST_CERT, HOST_KEY):
        if not required.is_file():
            raise SystemExit(f"Missing QEMU/prebuilt-component test asset: {required}")

    rootfs = Path(ROOTFS_MARKER.read_text(encoding="utf-8").strip()).resolve()
    if not (rootfs / "usr/bin/dropbearkey").is_file() or not (rootfs / "usr/bin/curl").is_file():
        raise SystemExit("The active Alpine rootfs lacks prebuilt Dropbear or curl")
    password = PASSWORD_FILE.read_text(encoding="utf-8").rstrip("\n")
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("LX-Rescue QEMU validation\n", encoding="utf-8")

    temp = Path(tempfile.mkdtemp(prefix="qemu-", suffix=".tempd", dir=ROOT / "tests"))
    process = None
    key_service = None
    service_log = None
    image_service = None
    image_log = None
    test_dnsmasq: list[subprocess.Popen] | None = None
    test_dnsmasq_log = None
    completed = False
    try:
        service_port = free_port()
        image_service_port = free_port()
        while image_service_port == service_port:
            image_service_port = free_port()
        test_dnsmasq, test_dnsmasq_log = setup_test_network(temp, image_service_port)
        discovery_file = prepare_test_discovery(temp)
        service_log = (temp / "hostkey-service.log").open("w", encoding="utf-8")
        key_service = subprocess.Popen([
            sys.executable, str(HOSTKEY_SERVICE),
            "--bind", "0.0.0.0", "--port", str(service_port),
            "--interface", TEST_TAP_IFACE, "--discovery-file", str(discovery_file),
            "--certificate", str(HOST_CERT),
            "--private-key", str(HOST_KEY),
        ], stdout=service_log, stderr=subprocess.STDOUT)
        time.sleep(0.5)
        if key_service.poll() is not None:
            service_log.flush()
            raise RuntimeError(f"Temporary discovery-only service failed: {(temp / 'hostkey-service.log').read_text(errors='replace')[-1000:]}")

        image_root = temp / "images"
        image_root.mkdir()
        image_version_dir = image_root / "lx-rescue" / "0.1.0"
        image_version_dir.mkdir(parents=True)
        shutil.copy2(KERNEL, image_version_dir / "bzImage")
        shutil.copy2(INITRAMFS, image_version_dir / "initramfs.cpio.gz")
        shutil.copy2(UEFI_IPXE, image_root / "snponly.efi")
        rendered_boot_dir = temp / "rendered-boot"
        build_pxe_tree(rendered_boot_dir, service_port, image_service_port, reboot_type=reboot_type)
        shutil.copy2(rendered_boot_dir / "boot.ipxe", image_root / "boot.ipxe")
        image_log = (temp / "image-service.log").open("w", encoding="utf-8")
        image_service = subprocess.Popen([
            sys.executable, "-m", "http.server", str(image_service_port),
            "--bind", "0.0.0.0", "--directory", str(image_root),
        ], stdout=image_log, stderr=subprocess.STDOUT)
        time.sleep(0.5)
        if image_service.poll() is not None:
            image_log.flush()
            raise RuntimeError(f"Temporary HTTP image service failed: {(temp / 'image-service.log').read_text(errors='replace')[-1000:]}")

        static_bin = prepare_static_tool(temp)
        dynamic_dir = temp / "dynamic"
        dynamic_bin, musl_loader, musl_libraries = prepare_dynamic_tool(dynamic_dir, rootfs)
        glibc_bin, glibc_loader, glibc_libraries = prepare_glibc_tool(temp)

        record(f"START: unknown-client BIOS PXE boot over {args.nic}, dynamic DHCP without a reservation, 256 MiB RAM, no disk")
        process = launch_qemu(temp, "bios", service_port, image_service_port, reboot_type=reboot_type, nic=args.nic)
        port = process._lx_port
        discovered = wait_for_discovery(discovery_file, TEST_MAC)
        image_log.flush()
        http_log_text = Path(temp / "image-service.log").read_text(encoding="utf-8", errors="replace")
        if 'GET /boot.ipxe HTTP/1.1" 200' not in http_log_text:
            raise RuntimeError("iPXE proxy-DHCP did not deliver the HTTP second-stage boot.ipxe script")
        if 'GET /lx-rescue/0.1.0/bzImage HTTP/1.1" 200' not in http_log_text or 'GET /lx-rescue/0.1.0/initramfs.cpio.gz HTTP/1.1" 200' not in http_log_text:
            raise RuntimeError("The second-stage script did not fetch both kernel and initramfs from the injected HTTP base URL")
        record("PASS: separate DHCP and proxy-DHCP servers delivered the second-stage script over HTTP; script fetched kernel and initramfs from the rendered server URL")
        TEST_GUEST_IP = discovered["ip"]
        SSH_HOST = TEST_GUEST_IP
        if not (TEST_GUEST_IP.startswith("10.253.254.") and discovered.get("mac") == TEST_MAC):
            raise RuntimeError(f"Discovery returned an unexpected client identity: {discovered!r}")
        if not discovered.get("hostname", "").startswith("lx-rescue-"):
            raise RuntimeError(f"Discovery did not include the unique guest hostname: {discovered!r}")
        public_key = discovered.get("ssh_public_key", "")
        if not public_key.startswith("ssh-ed25519 "):
            raise RuntimeError("Discovery did not return the SSH public key")
        console_fingerprint = wait_for_console_fingerprint(process)
        if console_fingerprint != discovered.get("ssh_fingerprint"):
            raise RuntimeError("The discovery fingerprint did not match the guest's own console output")
        if discovered.get("purpose") != "discovery_only":
            raise RuntimeError("The callback contains a non-discovery authorization purpose")
        lease_text = TEST_LEASE_FILE.read_text(encoding="ascii") if TEST_LEASE_FILE and TEST_LEASE_FILE.exists() else ""
        if TEST_MAC not in lease_text or TEST_GUEST_IP not in lease_text:
            raise RuntimeError("The unknown PXE client did not obtain a dynamic DHCP lease")
        if any("dhcp-host=" in (temp / name).read_text(encoding="ascii") for name in ("dnsmasq-primary-test.conf", "dnsmasq-proxy-test.conf")):
            raise RuntimeError("The unknown-client test unexpectedly contains a DHCP reservation")

        wait_for_ssh(port, password, timeout=90)
        info = remote(port, "uname -m; id -u; ip -4 -o addr show dev eth0; free -m", password)
        if "x86_64" not in info or TEST_GUEST_IP not in info or "\n0\n" not in info:
            raise RuntimeError(f"Unexpected architecture, DHCP address or SSH identity: {info[-500:]!r}")
        record(f"PASS: unknown BIOS PXE client received dynamic DHCP {TEST_GUEST_IP}, boot-time root/password SSH was available, and HTTPS callback recorded discovery-only data in 256 MiB")
        if args.nic == "pcnet":
            nic_info = remote(port, "cat /sys/class/net/eth0/device/modalias; basename $(readlink -f /sys/class/net/eth0/device/driver/module)", password)
            if "v00001022d00002000" not in nic_info or "pcnet32" not in nic_info:
                raise RuntimeError(f"AMD PCnet 1022:2000 did not bind to pcnet32: {nic_info[-300:]!r}")
            record("PASS: AMD PCnet PCI 1022:2000 bound to the prebuilt pcnet32 module and obtained DHCP before callback and SSH")

        if args.skip_reboot:
            record("INCOMPLETE: BIOS reboot-to-PXE stage skipped by request")
        else:
            first_callback_count = discovered["callback_count"]
            before_reboot = remote(
                port,
                "if grep -Eq '/dev/(sd|vd|nvme)' /proc/mounts; then echo BLOCK_DEVICE_AUTOMOUNTED; exit 9; else echo NO_BLOCK_DEVICE_MOUNT; fi",
                password,
            )
            if "NO_BLOCK_DEVICE_MOUNT" not in before_reboot:
                raise RuntimeError("A block device was mounted automatically in the no-disk boot")
            remote(port, "echo reboot-sentinel >/tmp/lx-reboot-sentinel", password)
            remote(port, "reboot -f </dev/null >/dev/null 2>&1 &", password, check=False, timeout=10)
            wait_for_ssh(port, password, timeout=180)
            callback_deadline = time.monotonic() + 60
            after_reboot = discovered
            while time.monotonic() < callback_deadline:
                try:
                    current_doc = json.loads(discovery_file.read_text(encoding="utf-8"))
                    after_reboot = current_doc["clients"][TEST_MAC]
                    if after_reboot.get("callback_count", 0) > first_callback_count:
                        break
                except (OSError, json.JSONDecodeError, KeyError):
                    pass
                time.sleep(1)
            if after_reboot.get("callback_count", 0) <= first_callback_count:
                raise RuntimeError("The rebooted client did not repeat its HTTPS discovery callback")
            reboot_fingerprint = wait_for_console_fingerprint_number(process, 2)
            if after_reboot.get("ssh_fingerprint") != reboot_fingerprint:
                raise RuntimeError("The reboot discovery fingerprint did not match the new in-RAM host key")
            remote(port, "echo LX_REBOOT_RESTORED_SSH", password)
            volatile = remote(port, "test ! -e /tmp/lx-reboot-sentinel && echo LX_REBOOT_CLEARED", password)
            if "LX_REBOOT_CLEARED" not in volatile:
                raise RuntimeError("A temporary file survived the PXE reboot")
            time.sleep(2)
            if process.poll() is not None:
                raise RuntimeError("QEMU exited during reboot-to-PXE validation")
            record("PASS: reboot returned through PXE without a DHCP reservation, SSH/password started without authorization callback, discovery repeated, the in-RAM key matched the console, and /tmp was cleared")

        if args.reboot_only:
            record("INCOMPLETE: reboot-only diagnostic; UEFI, tools and storage stages were not run")
            stop_qemu(process)
            process = None
            completed = True
            return 0

        no_hostkey_check = remote(port, "echo LX_RESCUE_HOSTKEY_CHECK_DISABLED", password)
        if "LX_RESCUE_HOSTKEY_CHECK_DISABLED" not in no_hostkey_check:
            raise RuntimeError("Password SSH failed with the requested disabled host-key check")
        record("PASS: SSH password connection works with strict host-key checking disabled by project policy")

        interfaces = remote(port, "test -c /dev/console && test -d /dev/pts && test -r /proc/cpuinfo && test -d /sys/class/net && echo DEV_PROC_SYS_OK", password)
        if "DEV_PROC_SYS_OK" not in interfaces:
            raise RuntimeError("/dev, /proc or /sys check failed")
        filesystems = remote(port, "for m in ext2 ext4 exfat ntfs3 vfat nls_cp437 nls_iso8859-1 nls_utf8; do /sbin/modprobe \"$m\" || exit 1; done; cat /proc/filesystems", password)
        for filesystem in ("ext2", "ext4", "vfat", "exfat", "ntfs3"):
            if filesystem not in filesystems:
                raise RuntimeError(f"Kernel filesystem driver missing: {filesystem}")
        record("PASS: /dev, /proc, /sys and requested ext/FAT/exFAT/NTFS drivers are available")

        script_fixture = temp / "external-tool.sh"
        script_fixture.write_text("#!/bin/sh\necho LX_EXTERNAL_SCRIPT_OK\n", encoding="ascii")
        script_fixture.chmod(0o755)
        remote(port, "mkdir -p /tmp/lx-tools/lib /tmp/lx-tools/glibc", password)
        scp(port, str(static_bin), "root@127.0.0.1:/tmp/lx-tools/lx-static", password)
        scp(port, str(dynamic_bin), "root@127.0.0.1:/tmp/lx-tools/lx-dynamic-curl", password)
        for library in musl_libraries:
            scp(port, str(library), f"root@127.0.0.1:/tmp/lx-tools/lib/{library.name}", password)
        scp(port, str(glibc_bin), "root@127.0.0.1:/tmp/lx-tools/glibc-true", password)
        for library in glibc_libraries:
            scp(port, str(library), f"root@127.0.0.1:/tmp/lx-tools/glibc/{library.name}", password)
        scp(port, str(script_fixture), "root@127.0.0.1:/tmp/lx-tools/external-tool.sh", password)
        remote(port, "ln -s /tmp/lx-tools/lx-static /tmp/lx-tools/busybox", password)
        tools_output = remote(
            port,
            "/tmp/lx-tools/busybox echo LX_STATIC_TOOL_OK && /tmp/lx-tools/lib/ld-musl-x86_64.so.1 --library-path /tmp/lx-tools/lib /tmp/lx-tools/lx-dynamic-curl --version && echo LX_DYNAMIC_MUSL_OK && /tmp/lx-tools/glibc/ld-linux-x86-64.so.2 --library-path /tmp/lx-tools/glibc /tmp/lx-tools/glibc-true && echo LX_DYNAMIC_GLIBC_OK && /tmp/lx-tools/external-tool.sh",
            password,
        )
        for marker in ("LX_STATIC_TOOL_OK", "LX_DYNAMIC_MUSL_OK", "LX_DYNAMIC_GLIBC_OK", "LX_EXTERNAL_SCRIPT_OK"):
            if marker not in tools_output:
                raise RuntimeError(f"Transferred prebuilt tool missing output marker {marker}: {tools_output[-500:]!r}")
        remote(port, "printf 'LX_SFTP_RETURN_OK\\n' > /tmp/lx-tools/return.txt", password)
        returned = temp / "return.txt"
        scp(port, "root@127.0.0.1:/tmp/lx-tools/return.txt", str(returned), password)
        if "LX_SFTP_RETURN_OK" not in returned.read_text(encoding="utf-8"):
            raise RuntimeError("SFTP download content did not match")
        record("PASS: SFTP upload/download, transferred script, static BusyBox, dynamic musl/GLIBC tools and libraries")

        stop_qemu(process)
        process = None

        record("START: UEFI HTTP Boot via PXE-discovered DHCP, 256 MiB RAM, no disk")
        process = launch_qemu(temp, "uefi", service_port, image_service_port, uefi=True, reboot_type=reboot_type, nic=args.nic)
        wait_for_ssh(process._lx_port, password, timeout=180)
        uefi_output = remote(process._lx_port, "uname -m; id -u", password)
        if "x86_64" not in uefi_output or "\n0\n" not in uefi_output:
            raise RuntimeError(f"UEFI HTTP Boot did not reach root SSH: {uefi_output[-300:]!r}")
        uefi_log = (temp / "uefi.serial.log").read_text(encoding="utf-8", errors="replace")
        if "iPXE 2.0.0" not in uefi_log or "Run /init as init process" not in uefi_log:
            raise RuntimeError("UEFI did not use the verified iPXE 2.0.0 binary and execute the initramfs init")
        stop_qemu(process)
        process = None
        record("PASS: UEFI HTTP Boot via iPXE 2.0.0 reaches root/password SSH with host-key checking disabled")

        record("START: SATA/AHCI, NVMe and USB mass-storage enumeration")
        for name, filesystem in (("sata", "ext4"), ("nvme", "ext3"), ("usb", "ext2")):
            image = temp / f"{name}.img"
            subprocess.run(["qemu-img", "create", "-f", "raw", str(image), "32M"], check=True, stdout=subprocess.DEVNULL)
            mkfs = shutil.which(f"mkfs.{filesystem}") or f"/usr/sbin/mkfs.{filesystem}"
            subprocess.run([mkfs, "-F", "-q", str(image)], check=True)
        process = launch_qemu(temp, "storage", service_port, image_service_port, storage=True, reboot_type=reboot_type, nic=args.nic)
        port = process._lx_port
        wait_for_ssh(port, password, timeout=180)
        mounts = remote(
            port,
            "if grep -Eq '/dev/(sd|nvme)' /proc/mounts; then echo BLOCK_DEVICE_AUTOMOUNTED; exit 9; else echo NO_AUTO_MOUNT; fi",
            password,
        )
        if "NO_AUTO_MOUNT" not in mounts:
            raise RuntimeError("A test disk was mounted automatically")
        record("PASS: QEMU SATA/NVMe/USB disks were not mounted automatically")
        devices = remote(
            port,
            "for m in ahci nvme xhci-pci xhci-hcd ehci-pci ehci-hcd ohci-pci ohci-hcd uhci-hcd usb-storage uas sd_mod; do /sbin/modprobe \"$m\" || exit 1; done; for d in /dev/sda /dev/nvme0n1 /dev/sdb; do test -b $d || exit 10; done; echo SATA_NVME_USB_OK",
            password,
            timeout=120,
        )
        if "SATA_NVME_USB_OK" not in devices:
            raise RuntimeError(f"Expected virtual storage devices were not found: {devices[-300:]!r}")
        record("PASS: SATA/AHCI, NVMe and USB mass-storage devices enumerate")
        remote(port, "mkdir -p /mnt/lx-test && mount -t ext4 -o ro /dev/sda /mnt/lx-test", password)
        ro = remote(port, "grep ' /mnt/lx-test ' /proc/mounts", password)
        if "ro," not in ro and " ro," not in ro:
            raise RuntimeError("Manual read-only mount did not report read-only")
        record("PASS: an explicit read-only ext4 mount succeeds")
        remote(port, "umount /mnt/lx-test && mount -t ext3 -o ro /dev/nvme0n1 /mnt/lx-test && umount /mnt/lx-test && mount -t ext2 -o ro /dev/sdb /mnt/lx-test && umount /mnt/lx-test", password)
        remote(port, "mount -t ext4 -o rw /dev/sda /mnt/lx-test && echo authorized-write >/mnt/lx-test/write-check && test -s /mnt/lx-test/write-check && umount /mnt/lx-test", password)
        record("PASS: SATA/AHCI, NVMe and USB mass storage enumerate; no auto-mount; explicit RO/RW mounts work")
        stop_qemu(process)
        process = None

        if args.skip_reboot:
            record("INCOMPLETE: BIOS/UEFI, SSH, tools and storage passed; reboot-to-PXE remains unvalidated")
        else:
            record("PASS: all QEMU validation stages completed")
        completed = True
        return 0
    finally:
        if process is not None:
            stop_qemu(process)
        if key_service is not None and key_service.poll() is None:
            key_service.terminate()
            try:
                key_service.wait(timeout=5)
            except subprocess.TimeoutExpired:
                key_service.kill()
                key_service.wait(timeout=5)
        if service_log is not None:
            service_log.close()
        if image_service is not None and image_service.poll() is None:
            image_service.terminate()
            try:
                image_service.wait(timeout=5)
            except subprocess.TimeoutExpired:
                image_service.kill()
                image_service.wait(timeout=5)
        if image_log is not None:
            image_log.close()
        stop_test_network(test_dnsmasq, test_dnsmasq_log)
        if completed:
            shutil.rmtree(temp)
        else:
            record(f"DIAGNOSTICS: QEMU temporary files retained at {temp}")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        record(f"FAIL: {error}")
        raise SystemExit(1)

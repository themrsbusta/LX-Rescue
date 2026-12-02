#!/usr/bin/env python3
"""Validate boot-time root/password SSH when HTTPS discovery is unavailable and available."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
import tarfile
import xml.etree.ElementTree as ET
from pathlib import Path

import pexpect

ROOT = Path(__file__).resolve().parent.parent
KERNEL = ROOT / "artifacts/bzImage"
INITRAMFS = ROOT / "artifacts/initramfs.cpio.gz"
DISCOVERY_SERVICE = ROOT / "scripts/lx-rescue-hostkey.py"
STATIC_APK = ROOT / "vendor/alpine/packages/busybox-static-1.37.0-r31.apk"
MAC = "52:54:00:6c:78:72"
VM_NAME = f"lx-rescue-pcnet-{os.getpid()}"


def run(arguments: list[str], *, input_text: str | None = None, timeout: int = 30) -> str:
    result = subprocess.run(arguments, input=input_text, capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}): {arguments[0]} {result.stderr[-1000:]}")
    return result.stdout


def generate_test_pki(directory: Path) -> tuple[Path, Path, Path]:
    ca_config = directory / "ca.cnf"
    ca_config.write_text(
        "[req]\ndistinguished_name=dn\nx509_extensions=v3_ca\nprompt=no\n"
        "[dn]\nCN=LX-Rescue temporary QEMU test CA\n"
        "[v3_ca]\nbasicConstraints=critical,CA:TRUE\nkeyUsage=critical,keyCertSign,cRLSign\nsubjectKeyIdentifier=hash\n",
        encoding="ascii",
    )
    ca_key, ca_cert = directory / "ca.key", directory / "ca.crt"
    run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-keyout", str(ca_key), "-out", str(ca_cert), "-config", str(ca_config)])
    server_key, server_csr, server_cert = directory / "server.key", directory / "server.csr", directory / "server.crt"
    run(["openssl", "req", "-new", "-newkey", "rsa:2048", "-nodes", "-keyout", str(server_key), "-out", str(server_csr), "-subj", "/CN=lx-rescue-pxe"])
    extensions = directory / "server.ext"
    extensions.write_text(
        "basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\n"
        "extendedKeyUsage=serverAuth\nsubjectAltName=DNS:lx-rescue-pxe\n", encoding="ascii"
    )
    run(["openssl", "x509", "-req", "-in", str(server_csr), "-CA", str(ca_cert), "-CAkey", str(ca_key), "-CAcreateserial", "-out", str(server_cert), "-days", "1", "-extfile", str(extensions)])
    return ca_cert, server_cert, server_key


def create_test_initramfs(directory: Path, ca_cert: Path, password: str) -> Path:
    password_file = directory / "test-root-password"
    fd = os.open(password_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as stream:
        stream.write(password + "\n")
    output = directory / "initramfs-test.cpio.gz"
    subprocess.run(
        [
            "python3", str(ROOT / "scripts/initramfs-image.py"), "personalize",
            "--input", str(INITRAMFS), "--output", str(output),
            "--password-file", str(password_file), "--ca-file", str(ca_cert),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    output.chmod(0o644)
    subprocess.run(["gzip", "-t", str(output)], check=True)
    return output


def network_details() -> tuple[str, str]:
    info = run(["virsh", "net-info", "default"])
    if "Active:         yes" not in info:
        raise RuntimeError("The existing isolated libvirt default network is not active")
    bridge = next((line.split(":", 1)[1].strip() for line in info.splitlines() if line.startswith("Bridge:")), None)
    xml = ET.fromstring(run(["virsh", "net-dumpxml", "default"]))
    ip_node = xml.find("./ip")
    host_ip = ip_node.get("address") if ip_node is not None else None
    if not bridge or not host_ip:
        raise RuntimeError("Could not determine the isolated libvirt network")
    return bridge, host_ip


def create_domain_xml(directory: Path, kernel: Path, initramfs: Path, host_ip: str, port: int) -> Path:
    domain = ET.Element("domain", {"type": "kvm"})
    ET.SubElement(domain, "name").text = VM_NAME
    ET.SubElement(domain, "memory", {"unit": "MiB"}).text = "256"
    ET.SubElement(domain, "currentMemory", {"unit": "MiB"}).text = "256"
    ET.SubElement(domain, "vcpu", {"placement": "static"}).text = "1"
    os_node = ET.SubElement(domain, "os")
    ET.SubElement(os_node, "type", {"arch": "x86_64", "machine": "pc"}).text = "hvm"
    ET.SubElement(os_node, "kernel").text = str(kernel)
    ET.SubElement(os_node, "initrd").text = str(initramfs)
    ET.SubElement(os_node, "cmdline").text = f"console=ttyS0 rdinit=/init lxrescue.server={host_ip} lxrescue.port={port} reboot=kbd"
    ET.SubElement(domain, "features").append(ET.Element("acpi"))
    devices = ET.SubElement(domain, "devices")
    ET.SubElement(devices, "emulator").text = "/usr/bin/qemu-system-x86_64"
    interface = ET.SubElement(devices, "interface", {"type": "network"})
    ET.SubElement(interface, "mac", {"address": MAC})
    ET.SubElement(interface, "source", {"network": "default"})
    ET.SubElement(interface, "model", {"type": "pcnet"})
    serial = ET.SubElement(devices, "serial", {"type": "pty"})
    ET.SubElement(serial, "target", {"port": "0"})
    console = ET.SubElement(devices, "console", {"type": "pty"})
    ET.SubElement(console, "target", {"type": "serial", "port": "0"})
    video = ET.SubElement(devices, "video")
    ET.SubElement(video, "model", {"type": "none"})
    path = directory / "domain.xml"
    ET.ElementTree(domain).write(path, encoding="unicode")
    return path


def ssh_readonly(host: str, password: str, command: str) -> str:
    args = [
        "ssh", "-T", "-p", "22", "-o", "StrictHostKeyChecking=no",
        "-o", "UserKnownHostsFile=/dev/null", "-o", "GlobalKnownHostsFile=/dev/null",
        "-o", "PreferredAuthentications=password", "-o", "PubkeyAuthentication=no",
        "-o", "ConnectTimeout=5", "-o", "LogLevel=ERROR", f"root@{host}", command,
    ]
    child = pexpect.spawn(args[0], args[1:], encoding="utf-8", timeout=25, echo=False)
    try:
        result = child.expect([r"(?i)password:", pexpect.EOF, pexpect.TIMEOUT])
        if result != 0:
            raise RuntimeError("SSH did not request the test password")
        child.sendline(password)
        child.expect(pexpect.EOF)
        output = (child.before or "").replace("\r\n", "\n").replace("\r", "\n")
        child.close()
        if child.exitstatus != 0:
            raise RuntimeError(f"SSH read-only command failed: {output[-500:]}")
        return output
    except pexpect.TIMEOUT as error:
        child.close(force=True)
        raise RuntimeError("SSH read-only command timed out") from error


def scp_password(arguments: list[str], password: str, timeout: int = 45) -> None:
    child = pexpect.spawn("scp", arguments, encoding="utf-8", timeout=timeout, echo=False)
    try:
        result = child.expect([r"(?i)password:", pexpect.EOF, pexpect.TIMEOUT])
        if result != 0:
            raise RuntimeError("SCP did not request the temporary test password")
        child.sendline(password)
        child.expect(pexpect.EOF)
        output = (child.before or "").replace("\r\n", "\n").replace("\r", "\n")
        child.close()
        if child.exitstatus != 0:
            raise RuntimeError(f"SCP transfer failed: {output[-500:]}")
    except pexpect.TIMEOUT as error:
        child.close(force=True)
        raise RuntimeError("SCP transfer timed out") from error


def main() -> int:
    for path in (KERNEL, INITRAMFS, DISCOVERY_SERVICE, STATIC_APK):
        if not path.is_file():
            raise RuntimeError(f"Required prebuilt test input is missing: {path}")
    subprocess.run(
        ["sha256sum", "-c", "SHA256SUMS"],
        cwd=ROOT / "vendor/alpine/packages",
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    )
    bridge, host_ip = network_details()
    with tempfile.TemporaryDirectory(prefix="lx-rescue-pcnet-ssh-") as temporary:
        directory = Path(temporary)
        vm_temp = tempfile.TemporaryDirectory(prefix="lx-rescue-pcnet-vm-")
        vm_directory = Path(vm_temp.name)
        vm_directory.chmod(0o755)
        password = __import__("secrets").token_urlsafe(24)
        ca_cert, server_cert, server_key = generate_test_pki(directory)
        test_initramfs = create_test_initramfs(directory, ca_cert, password)
        kernel_copy = vm_directory / "bzImage"
        shutil.copy2(KERNEL, kernel_copy)
        kernel_copy.chmod(0o644)
        initramfs_copy = vm_directory / "initramfs.cpio.gz"
        shutil.copy2(test_initramfs, initramfs_copy)
        initramfs_copy.chmod(0o644)
        discovery_dir = directory / "discovery"
        discovery_dir.mkdir(mode=0o700)
        discovery_file = discovery_dir / "clients.json"
        port = int(run(["python3", "-c", "import socket; s=socket.socket(); s.bind(('0.0.0.0',0)); print(s.getsockname()[1]); s.close()"], timeout=10).strip())
        service_log_path = directory / "discovery-service.log"
        service_log = None
        service = None
        domain_started = False
        console = None
        try:
            xml_path = create_domain_xml(vm_directory, kernel_copy, initramfs_copy, host_ip, port)
            run(["virsh", "create", str(xml_path)], timeout=45)
            domain_started = True
            console = pexpect.spawn("virsh", ["console", VM_NAME], encoding="utf-8", timeout=2)

            deadline = time.monotonic() + 180
            serial_text = ""
            ip_address = None
            while time.monotonic() < deadline:
                try:
                    console.expect([pexpect.TIMEOUT, pexpect.EOF], timeout=1)
                    serial_text += console.before or ""
                except pexpect.ExceptionPexpect:
                    pass
                for line in serial_text.splitlines():
                    if "LX-Rescue DHCP lease:" in line:
                        parts = line.split()
                        if len(parts) > 3:
                            ip_address = parts[3]
                if ip_address and "authentication=password" in serial_text:
                    break
                time.sleep(0.5)
            if not ip_address or "authentication=password" not in serial_text:
                raise RuntimeError(f"Guest did not start password SSH independently of discovery: {serial_text[-1800:]}")

            output = ssh_readonly(ip_address, password, "hostname; id -u; ip -4 -o addr show dev eth0; cat /sys/class/net/eth0/device/modalias; grep '^pcnet32 ' /proc/modules")
            if "lx-rescue-" not in output or "\n0\n" not in output or ip_address not in output or "v00001022d00002000" not in output or "pcnet32 " not in output:
                raise RuntimeError(f"Boot-time root/password SSH or PCnet validation failed: {output[-1000:]}")
            print(f"PASS: PCnet DHCP assigned {ip_address}; root/password SSH ran a remote command before the HTTPS discovery service existed.")

            static_tool = directory / "busybox.static"
            with tarfile.open(STATIC_APK, "r:gz") as package:
                member = package.extractfile("bin/busybox.static")
                if member is None:
                    raise RuntimeError("Verified prebuilt BusyBox APK lacks the static executable")
                static_tool.write_bytes(member.read())
            static_tool.chmod(0o755)
            fixture = directory / "external-tool.sh"
            fixture.write_text("#!/bin/sh\necho LX_TRANSFERRED_SCRIPT_OK\n", encoding="ascii")
            fixture.chmod(0o755)
            ssh_options = [
                "-P", "22", "-q", "-o", "PreferredAuthentications=password",
                "-o", "PubkeyAuthentication=no", "-o", "StrictHostKeyChecking=no",
                "-o", "UserKnownHostsFile=/dev/null", "-o", "GlobalKnownHostsFile=/dev/null",
                "-o", "LogLevel=ERROR",
            ]
            scp_password([*ssh_options, str(static_tool), f"root@{ip_address}:/tmp/busybox"], password)
            scp_password([*ssh_options, str(fixture), f"root@{ip_address}:/tmp/lx-rescue-script"], password)
            output_tools = ssh_readonly(ip_address, password, "chmod +x /tmp/busybox /tmp/lx-rescue-script && /tmp/busybox echo LX_STATIC_TOOL_OK && /tmp/lx-rescue-script")
            if "LX_STATIC_TOOL_OK" not in output_tools or "LX_TRANSFERRED_SCRIPT_OK" not in output_tools:
                raise RuntimeError(f"Transferred static tool or script did not execute: {output_tools[-600:]}")
            source_reply = directory / "reply.txt"
            returned = directory / "returned.txt"
            source_reply.write_text("LX_SFTP_RETURN_OK\n", encoding="ascii")
            scp_password([*ssh_options, str(source_reply), f"root@{ip_address}:/tmp/lx-rescue-reply"], password)
            scp_password([*ssh_options, f"root@{ip_address}:/tmp/lx-rescue-reply", str(returned)], password)
            if returned.read_text(encoding="ascii") != "LX_SFTP_RETURN_OK\n":
                raise RuntimeError("SFTP upload/download round-trip changed the payload")
            print("PASS: SFTP transferred files in both directions; a prebuilt static BusyBox and transferred script executed in RAM.")

            service_log = service_log_path.open("w", encoding="utf-8")
            service = subprocess.Popen([
                "python3", str(DISCOVERY_SERVICE), "--bind", host_ip, "--port", str(port),
                "--interface", bridge, "--discovery-file", str(discovery_file),
                "--certificate", str(server_cert), "--private-key", str(server_key),
            ], stdout=service_log, stderr=subprocess.STDOUT)
            time.sleep(0.5)
            if service.poll() is not None:
                service_log.flush()
                raise RuntimeError(f"Temporary discovery-only service failed: {service_log_path.read_text(errors='replace')[-1000:]}")

            authorization_status = run([
                "curl", "--silent", "--output", "/dev/null", "--write-out", "%{http_code}",
                "--cacert", str(ca_cert), "--resolve", f"lx-rescue-pxe:{port}:{host_ip}",
                f"https://lx-rescue-pxe:{port}/v1/authorization/{MAC}",
            ], timeout=10).strip()
            if authorization_status != "404":
                raise RuntimeError(f"Removed SSH authorization endpoint returned HTTP {authorization_status}, expected 404")
            print("PASS: the removed SSH authorization endpoint returns HTTP 404.")

            deadline = time.monotonic() + 90
            discovery = None
            while time.monotonic() < deadline:
                try:
                    doc = json.loads(discovery_file.read_text(encoding="utf-8"))
                    discovery = doc.get("clients", {}).get(MAC)
                except (OSError, json.JSONDecodeError):
                    pass
                if discovery:
                    break
                time.sleep(1)
            if not discovery or discovery.get("purpose") != "discovery_only":
                log = service_log_path.read_text(errors="replace")[-1200:]
                raise RuntimeError(f"Discovery callback was not recorded without authorization semantics: {log}")
            if discovery.get("ip") != ip_address or discovery.get("mac") != MAC:
                raise RuntimeError(f"Discovery callback reported an unexpected client: {discovery!r}")
            if discovery.get("ssh_host_key_verified") is not False or discovery.get("link_layer_verified") is not True:
                raise RuntimeError(f"Discovery data verification status is incorrect: {discovery!r}")
            if discovery.get("ssh_fingerprint") not in serial_text:
                # The console may have emitted the fingerprint after the DHCP line.
                try:
                    console.expect([pexpect.TIMEOUT, pexpect.EOF], timeout=1)
                    serial_text += console.before or ""
                except pexpect.ExceptionPexpect:
                    pass
                if discovery.get("ssh_fingerprint") not in serial_text:
                    raise RuntimeError("Discovery fingerprint did not match the boot console")
            print("PASS: HTTPS callback recorded IP/MAC/hostname/key fingerprint for discovery only.")

            output_after = ssh_readonly(ip_address, password, "id -u; echo SSH_STILL_ACTIVE")
            if "\n0\n" not in output_after or "SSH_STILL_ACTIVE" not in output_after:
                raise RuntimeError("Discovery callback changed or gated the SSH session")
            print("PASS: callback success did not gate root/password SSH; no enrollment or authorization endpoint was used.")
            print(f"PASS: diskless 256 MiB PCnet integration completed on the existing isolated libvirt network ({bridge}).")
            return 0
        finally:
            if console is not None and console.isalive():
                console.close(force=True)
            if domain_started:
                subprocess.run(["virsh", "destroy", VM_NAME], capture_output=True, text=True, timeout=30)
            if service is not None and service.poll() is None:
                service.terminate()
                try:
                    service.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    service.kill()
                    service.wait(timeout=5)
            if service_log is not None:
                service_log.close()
            vm_temp.cleanup()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        raise SystemExit(f"FAIL: {error}")

#!/usr/bin/env python3
"""Collect HTTPS discovery callbacks from booted LX-Rescue clients."""

from __future__ import annotations

import argparse
import base64
import binascii
import fcntl
import hashlib
import ipaddress
import json
import os
import re
import ssl
import struct
import tempfile
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

MAC_RE = re.compile(r"^[0-9a-f]{2}(?::[0-9a-f]{2}){5}$")
HOST_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]{0,62}$")
FINGERPRINT_RE = re.compile(r"^SHA256:[A-Za-z0-9+/]{43}$")
PUBLIC_KEY_RE = re.compile(r"^ssh-ed25519 [A-Za-z0-9+/]+={0,2}$")
MAX_BODY = 8192
PRIVATE_IPV4_NETWORKS = tuple(
    ipaddress.ip_network(value)
    for value in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def valid_mac(value: object) -> bool:
    if not isinstance(value, str) or not MAC_RE.fullmatch(value):
        return False
    octets = bytes.fromhex(value.replace(":", ""))
    return not (octets[0] & 1) and any(octets)


def is_private_client_address(value: str) -> bool:
    try:
        address = ipaddress.IPv4Address(value)
    except ipaddress.AddressValueError:
        return False
    return any(address in network for network in PRIVATE_IPV4_NETWORKS)


def ssh_fingerprint(public_key: str) -> str | None:
    """Return OpenSSH SHA-256 fingerprint after validating an Ed25519 key blob."""
    if not PUBLIC_KEY_RE.fullmatch(public_key):
        return None
    try:
        blob = base64.b64decode(public_key.split()[1], validate=True)
    except (binascii.Error, ValueError):
        return None
    if len(blob) < 4:
        return None
    key_type_length = struct.unpack(">I", blob[:4])[0]
    offset = 4
    if key_type_length != len(b"ssh-ed25519") or blob[offset:offset + key_type_length] != b"ssh-ed25519":
        return None
    offset += key_type_length
    if len(blob) < offset + 4:
        return None
    key_length = struct.unpack(">I", blob[offset:offset + 4])[0]
    offset += 4
    if key_length != 32 or len(blob) != offset + key_length:
        return None
    digest = base64.b64encode(hashlib.sha256(blob).digest()).decode("ascii").rstrip("=")
    return f"SHA256:{digest}"


def arp_mac(address: str, interface: str) -> str | None:
    try:
        lines = Path("/proc/net/arp").read_text(encoding="ascii").splitlines()[1:]
    except OSError:
        return None
    for line in lines:
        fields = line.split()
        if (
            len(fields) >= 6
            and fields[0] == address
            and fields[3] != "00:00:00:00:00:00"
            and fields[5] == interface
        ):
            return fields[3].lower()
    return None


def atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        os.fchmod(fd, 0o640)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, sort_keys=True, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


class DiscoveryServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, handler, interface: str, discovery_file: Path):
        super().__init__(address, handler)
        self.interface = interface
        self.discovery_file = discovery_file
        self._discovery_lock = threading.Lock()

    def direct_link_matches_client(self, peer_ip: str, reported_ip: str, mac: str) -> bool:
        try:
            peer = str(ipaddress.IPv4Address(peer_ip))
            reported = str(ipaddress.IPv4Address(reported_ip))
        except ipaddress.AddressValueError:
            return False
        return peer == reported and arp_mac(peer, self.interface) == mac

    def record_discovery(
        self,
        *,
        mac: str,
        address: str,
        hostname: str,
        fingerprint: str,
        public_key: str,
        callback_source_ip: str,
        link_layer_verified: bool,
    ) -> None:
        now = utc_now()
        with self._discovery_lock:
            lock_path = self.discovery_file.parent / f".{self.discovery_file.name}.lock"
            lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o640)
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX)
                try:
                    document = json.loads(self.discovery_file.read_text(encoding="utf-8"))
                    if (
                        not isinstance(document, dict)
                        or document.get("schema_version") != 1
                        or not isinstance(document.get("clients"), dict)
                    ):
                        raise ValueError("Discovery database has an unsupported format")
                except FileNotFoundError:
                    document = {"schema_version": 1, "clients": {}}
                previous = document["clients"].get(mac, {})
                if not isinstance(previous, dict):
                    previous = {}
                document["clients"][mac] = {
                    "mac": mac,
                    "ip": address,
                    "callback_source_ip": callback_source_ip,
                    "hostname": hostname,
                    "ssh_fingerprint": fingerprint,
                    "ssh_public_key": public_key,
                    "ssh_host_key_verified": False,
                    "link_layer_verified": link_layer_verified,
                    "purpose": "discovery_only",
                    "first_seen": previous.get("first_seen", now),
                    "last_seen": now,
                    "callback_count": int(previous.get("callback_count", 0)) + 1,
                }
                atomic_json(self.discovery_file, document)
            finally:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
                os.close(lock_fd)


class Handler(BaseHTTPRequestHandler):
    server: DiscoveryServer
    server_version = "LX-Rescue-Discovery/1"

    def log_message(self, format: str, *args) -> None:
        print(f"{self.log_date_time_string()} {self.client_address[0]} {format % args}", flush=True)

    def send_json(self, status: int, body: dict) -> None:
        data = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store, private")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        self.send_error(404)

    def do_POST(self) -> None:
        path = urlsplit(self.path)
        if path.path != "/v1/discovery" or path.query:
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send_error(400, "Invalid Content-Length")
            return
        if length <= 0 or length > MAX_BODY:
            self.send_error(413, "Callback payload is too large")
            return
        if self.headers.get_content_type() != "application/json":
            self.send_error(415, "Expected application/json")
            return
        try:
            payload = json.loads(self.rfile.read(length))
        except (json.JSONDecodeError, UnicodeDecodeError):
            self.send_error(400, "Invalid JSON")
            return
        if not isinstance(payload, dict):
            self.send_error(400, "Invalid discovery document")
            return

        mac = payload.get("mac")
        address = payload.get("ip")
        hostname = payload.get("hostname")
        fingerprint = payload.get("ssh_fingerprint")
        public_key = payload.get("ssh_public_key")
        if isinstance(mac, str):
            mac = mac.lower()
        if not valid_mac(mac):
            self.send_error(400, "Invalid client MAC")
            return
        try:
            address = str(ipaddress.IPv4Address(address))
        except (ipaddress.AddressValueError, TypeError):
            self.send_error(400, "Invalid client IPv4 address")
            return
        if not isinstance(hostname, str) or not HOST_RE.fullmatch(hostname):
            self.send_error(400, "Invalid client hostname")
            return
        if not isinstance(public_key, str) or not PUBLIC_KEY_RE.fullmatch(public_key):
            self.send_error(400, "Invalid SSH public key")
            return
        expected_fingerprint = ssh_fingerprint(public_key)
        if (
            not isinstance(fingerprint, str)
            or not FINGERPRINT_RE.fullmatch(fingerprint)
            or fingerprint != expected_fingerprint
        ):
            self.send_error(400, "SSH fingerprint does not match the reported public key")
            return
        peer_ip = self.client_address[0]
        if not is_private_client_address(peer_ip) or not is_private_client_address(address):
            self.send_error(403, "Discovery callbacks are limited to private IPv4 networks")
            return
        link_layer_verified = self.server.direct_link_matches_client(peer_ip, address, mac)

        try:
            self.server.record_discovery(
                mac=mac,
                address=address,
                hostname=hostname,
                fingerprint=fingerprint,
                public_key=public_key,
                callback_source_ip=peer_ip,
                link_layer_verified=link_layer_verified,
            )
        except (OSError, ValueError) as error:
            self.send_error(503, str(error))
            return
        self.send_json(200, {"accepted": True, "purpose": "discovery_only"})

    def do_PUT(self) -> None:
        self.send_error(405)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bind", required=True)
    parser.add_argument("--port", type=int, default=8445)
    parser.add_argument("--interface", required=True, help="host interface connected to the client LAN")
    parser.add_argument("--discovery-file", type=Path, required=True)
    parser.add_argument("--certificate", type=Path, required=True)
    parser.add_argument("--private-key", type=Path, required=True)
    args = parser.parse_args()
    if not (1 <= args.port <= 65535):
        parser.error("port must be between 1 and 65535")
    for path in (args.certificate, args.private_key):
        if not path.is_file():
            parser.error(f"required file does not exist: {path}")

    server = DiscoveryServer((args.bind, args.port), Handler, args.interface, args.discovery_file)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(args.certificate, args.private_key)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    print(f"LX-Rescue discovery-only service active on {args.bind}:{args.port}", flush=True)
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

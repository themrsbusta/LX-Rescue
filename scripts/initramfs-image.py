#!/usr/bin/env python3
"""Lock a public base initramfs or personalize a copy for one deployment.

The input and output are gzip-compressed newc (cpio) initramfs images. This
script changes only /etc/shadow's root entry and /etc/lx-rescue/pki/ca.pem.
It does not compile or alter any third-party component.
"""

from __future__ import annotations

import argparse
import gzip
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path


HEADER_SIZE = 110
FIELD_COUNT = 13
CA_PATH = "etc/lx-rescue/pki/ca.pem"
SHADOW_PATH = "etc/shadow"


@dataclass
class Entry:
    fields: list[int]
    name: str
    data: bytes


def normalized(name: str) -> str:
    return name.lstrip("./")


def parse_newc(archive: bytes) -> list[Entry]:
    entries: list[Entry] = []
    offset = 0
    trailer_seen = False
    while offset < len(archive):
        header = archive[offset : offset + HEADER_SIZE]
        if len(header) != HEADER_SIZE or header[:6] not in (b"070701", b"070702"):
            raise ValueError("Input is not a complete newc initramfs archive")
        try:
            fields = [int(header[6 + i * 8 : 14 + i * 8], 16) for i in range(FIELD_COUNT)]
        except ValueError as exc:
            raise ValueError("Invalid newc header") from exc
        namesize, filesize = fields[11], fields[6]
        name_start = offset + HEADER_SIZE
        name_end = name_start + namesize
        data_start = (name_end + 3) & ~3
        data_end = data_start + filesize
        next_offset = (data_end + 3) & ~3
        if namesize < 1 or next_offset > len(archive):
            raise ValueError("Truncated newc entry")
        raw_name = archive[name_start : name_end - 1]
        if b"\0" in raw_name:
            raise ValueError("Invalid newc filename")
        name = raw_name.decode("utf-8", "strict")
        if name == "TRAILER!!!":
            trailer_seen = True
            entries.append(Entry(fields, name, b""))
            break
        entries.append(Entry(fields, name, archive[data_start:data_end]))
        offset = next_offset
    if not trailer_seen:
        raise ValueError("newc archive has no TRAILER!!! entry")
    return entries


def encode_entry(entry: Entry) -> bytes:
    fields = list(entry.fields)
    fields[6] = len(entry.data)
    fields[11] = len(entry.name.encode("utf-8")) + 1
    header = b"070701" + b"".join(f"{value:08x}".encode("ascii") for value in fields)
    name = entry.name.encode("utf-8") + b"\0"
    result = header + name
    result += b"\0" * ((-len(result)) % 4)
    result += entry.data
    result += b"\0" * ((-len(result)) % 4)
    return result


def encode_newc(entries: list[Entry]) -> bytes:
    return b"".join(encode_entry(entry) for entry in entries)


def replace_shadow(data: bytes, password_hash: bytes, *, must_be_locked: bool) -> bytes:
    lines = data.splitlines()
    found = False
    updated: list[bytes] = []
    for line in lines:
        fields = line.split(b":")
        if fields and fields[0] == b"root":
            if found or len(fields) < 2:
                raise ValueError("Invalid or duplicate root entry in /etc/shadow")
            found = True
            if must_be_locked and fields[1] != b"!":
                raise ValueError("Personalization accepts only a locked base image")
            fields[1] = password_hash
            line = b":".join(fields)
        updated.append(line)
    if not found:
        raise ValueError("No root entry found in /etc/shadow")
    return b"\n".join(updated) + (b"\n" if data.endswith(b"\n") else b"")


def password_hash(path: Path) -> bytes:
    raw = path.read_bytes()
    if raw.endswith(b"\n"):
        raw = raw[:-1]
    if not raw or len(raw) > 4096 or b"\0" in raw or b"\n" in raw or b"\r" in raw:
        raise ValueError("Password file must contain one non-empty line")
    result = subprocess.run(
        ["openssl", "passwd", "-6", "-stdin"],
        input=raw + b"\n",
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    digest = result.stdout.strip()
    if result.returncode or not re.fullmatch(rb"\$6\$[^\s$]+\$[^\s]+", digest):
        raise ValueError("OpenSSL could not create a SHA-512-crypt password hash")
    return digest


def validate_ca(path: Path) -> bytes:
    certificate = path.read_bytes()
    if b"-----BEGIN CERTIFICATE-----" not in certificate or b"PRIVATE" + b" KEY" in certificate:
        raise ValueError("CA file must contain a public PEM certificate only")
    result = subprocess.run(
        ["openssl", "x509", "-in", str(path), "-noout"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if result.returncode:
        raise ValueError("The supplied CA certificate is not valid PEM X.509")
    return certificate.rstrip(b"\n") + b"\n"


def transform(args: argparse.Namespace) -> None:
    entries = parse_newc(gzip.decompress(args.input.read_bytes()))
    shadow_count = 0
    ca_count = 0
    if args.mode == "lock":
        new_hash = b"!"
        ca_data = b""
    else:
        new_hash = password_hash(args.password_file)
        ca_data = validate_ca(args.ca_file)

    for entry in entries:
        path = normalized(entry.name)
        if path == SHADOW_PATH:
            shadow_count += 1
            entry.data = replace_shadow(
                entry.data,
                new_hash,
                must_be_locked=(args.mode == "personalize"),
            )
        elif path == CA_PATH:
            ca_count += 1
            if args.mode == "personalize" and entry.data:
                raise ValueError("Personalization accepts only a base image with an empty CA slot")
            entry.data = ca_data
        private_key_markers = (
            b"-----BEGIN " + b"PRIVATE KEY-----",
            b"-----BEGIN EC " + b"PRIVATE KEY-----",
            b"-----BEGIN RSA " + b"PRIVATE KEY-----",
            b"-----BEGIN OPENSSH " + b"PRIVATE KEY-----",
        )
        if any(marker in entry.data for marker in private_key_markers):
            raise ValueError("Refusing an image that contains a private key")

    if shadow_count != 1 or ca_count != 1:
        raise ValueError("Expected one /etc/shadow and one CA certificate slot")
    content = gzip.compress(encode_newc(entries), compresslevel=1, mtime=0)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{args.output.name}.", dir=args.output.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, 0o600 if args.mode == "personalize" else 0o644)
        os.replace(temporary, args.output)
    finally:
        temporary.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="mode", required=True)
    lock_parser = subparsers.add_parser("lock", help="remove deployment credentials from an image")
    lock_parser.add_argument("--input", type=Path, required=True)
    lock_parser.add_argument("--output", type=Path, required=True)
    deploy_parser = subparsers.add_parser("personalize", help="set one deployment's password hash and CA")
    deploy_parser.add_argument("--input", type=Path, required=True)
    deploy_parser.add_argument("--output", type=Path, required=True)
    deploy_parser.add_argument("--password-file", type=Path, required=True)
    deploy_parser.add_argument("--ca-file", type=Path, required=True)
    args = parser.parse_args()
    try:
        transform(args)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"initramfs-image: {exc}", file=sys.stderr)
        return 1
    print(f"Wrote {args.mode} initramfs: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

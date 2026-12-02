#!/usr/bin/env bash
set -euo pipefail

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd -P)
VERSION=${LX_RESCUE_VERSION:-0.2.1}
DIST="$ROOT/dist"
ARCHIVE="$DIST/LX-Rescue-$VERSION-x86_64.tar.gz"
CHECKSUMS="$DIST/LX-Rescue-$VERSION.SHA256SUMS"
COMPONENT_CHECKSUMS="$ROOT/checksums/RELEASE-COMPONENTS-$VERSION.sha256"

python3 "$ROOT/scripts/audit-publication.py"
file "$ROOT/artifacts/bzImage" | grep -Fq 'bzImage'
gzip -t "$ROOT/artifacts/initramfs.cpio.gz"
tar -tzf "$ROOT/vendor/ipxe/2.0.0/source-12798ec.tar.gz" >/dev/null
(cd "$ROOT/vendor/ipxe/2.0.0" && sha256sum -c SHA256SUMS)

mkdir -p "$ROOT/checksums" "$DIST"
(cd "$ROOT" && sha256sum \
	artifacts/bzImage \
	artifacts/initramfs.cpio.gz \
	vendor/ipxe/2.0.0/bin/snponly.efi \
	vendor/ipxe/2.0.0/bin/undionly.kpxe \
	> "$COMPONENT_CHECKSUMS")

temporary="$ARCHIVE.tmp"
rm -f "$temporary"
tar --sort=name --owner=0 --group=0 --numeric-owner \
	--exclude='./.git' --exclude='./private' --exclude='./certs' \
	--exclude='./licenses/corresponding/SOURCE_INPUTS.json' \
	--exclude='./build.tempd' --exclude='./dist' --exclude='./reports' \
	--exclude='*.tempd' --exclude='*/__pycache__' --exclude='*.pyc' \
	--exclude='./vendor/alpine/*.tar.gz' \
	--exclude='./vendor/alpine/packages/*.apk' \
	--exclude='./vendor/alpine/packages/APKINDEX*.tar.gz' \
	-C "$ROOT" -cf - . | gzip -n -9 >"$temporary"
mv -f "$temporary" "$ARCHIVE"

if tar -tzf "$ARCHIVE" | grep -Eq '(^|/)(private|certs|build\.tempd)(/|$)|\.tempd|__pycache__|\.pyc$|vendor/alpine/.*\.apk$|vendor/alpine/.*\.tar\.gz$'; then
	echo "Temporary build data or downloaded Alpine cache entered the package." >&2
	exit 1
fi
(cd "$DIST" && sha256sum "$(basename "$ARCHIVE")" > "$(basename "$CHECKSUMS")")

python3 - "$ARCHIVE" <<'PY'
import sys
import tarfile
from pathlib import Path
archive = Path(sys.argv[1])
with tarfile.open(archive, "r:gz") as stream:
    unpacked = sum(member.size for member in stream.getmembers() if member.isfile())
print(f"Release archive: {archive.stat().st_size} compressed bytes; {unpacked} file-content bytes uncompressed.")
print(f"SHA-256 file: {archive.parent / archive.name.replace('-x86_64.tar.gz', '.SHA256SUMS')}")
PY

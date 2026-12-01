#!/usr/bin/env bash
set -euo pipefail

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd -P)
BUILD="$ROOT/build.tempd"
ARTIFACTS="$ROOT/artifacts"
VENDOR="$ROOT/vendor/alpine"
PACKAGES="$VENDOR/packages"
NETBOOT="$VENDOR/alpine-netboot-3.24.4-x86_64.tar.gz"
MINIROOTFS="$VENDOR/alpine-minirootfs-3.24.4-x86_64.tar.gz"
KERNEL_RELEASE=6.18.60-0-lts
FINGERPRINT=0482D84022F52DF1C4E7CD43293ACD0907D9495A

[[ "$(id -u)" -eq 0 ]] || {
	echo "Run this assembly script through sudo; it assembles verified prebuilt components only." >&2
	exit 1
}

mkdir -p "$BUILD" "$ARTIFACTS" "$ROOT/reports"
python3 "$ROOT/scripts/fetch-alpine-inputs.py"
(cd "$VENDOR" && sha256sum -c alpine-netboot-3.24.4-x86_64.tar.gz.sha256)
(cd "$VENDOR" && sha256sum -c alpine-minirootfs-3.24.4-x86_64.tar.gz.sha256)
(cd "$PACKAGES" && sha256sum -c SHA256SUMS)

GNUPGHOME=$(mktemp -d "$BUILD/alpine-gnupg.XXXXXX")
chmod 0700 "$GNUPGHOME"
gpg --homedir "$GNUPGHOME" --batch --import "$VENDOR/alpine-release-signing-key.asc" >/dev/null 2>&1
actual_fingerprint=$(gpg --homedir "$GNUPGHOME" --with-colons --fingerprint "$FINGERPRINT" | awk -F: '$1 == "fpr" {print $10; exit}')
[[ "$actual_fingerprint" == "$FINGERPRINT" ]] || {
	echo "Alpine release-key fingerprint does not match the official download page." >&2
	exit 1
}
gpg --homedir "$GNUPGHOME" --verify "$VENDOR/alpine-netboot-3.24.4-x86_64.tar.gz.asc" "$NETBOOT"
gpg --homedir "$GNUPGHOME" --verify "$VENDOR/alpine-minirootfs-3.24.4-x86_64.tar.gz.asc" "$MINIROOTFS"

RELEASE_DIR=$(mktemp -d "$BUILD/alpine-release.XXXXXX")
tar -xzf "$NETBOOT" -C "$RELEASE_DIR" --strip-components=1 \
	boot/vmlinuz-lts boot/initramfs-lts boot/modloop-lts boot/config-6.18.60-0-lts
KERNEL="$RELEASE_DIR/vmlinuz-lts"
[[ -s "$KERNEL" && -s "$RELEASE_DIR/modloop-lts" && -s "$RELEASE_DIR/config-6.18.60-0-lts" ]]
file "$KERNEL" | grep -Fq 'bzImage'
strings "$KERNEL" | grep -F "$KERNEL_RELEASE" >/dev/null

if [[ -s "$BUILD/alpine-modloop/modules/$KERNEL_RELEASE/modules.dep" ]]; then
	MODULE_SOURCE="$BUILD/alpine-modloop/modules/$KERNEL_RELEASE"
	FIRMWARE_SOURCE="$BUILD/alpine-modloop/modules/firmware"
else
	MODLOOP_DIR=$(mktemp -d "$BUILD/alpine-modloop.XXXXXX")
	nice -n 10 ionice -c 3 unsquashfs -no-progress -d "$MODLOOP_DIR" "$RELEASE_DIR/modloop-lts"
	MODULE_SOURCE="$MODLOOP_DIR/modules/$KERNEL_RELEASE"
	FIRMWARE_SOURCE="$MODLOOP_DIR/modules/firmware"
fi
[[ -s "$MODULE_SOURCE/modules.dep" && -d "$FIRMWARE_SOURCE" ]]

ROOTFS=$(mktemp -d "$BUILD/alpine-rootfs.XXXXXX")
tar -xzf "$MINIROOTFS" -C "$ROOTFS"
mkdir -p "$ROOTFS/tmp/lx-apk"
find "$PACKAGES" -maxdepth 1 -type f -name '*.apk' ! -name 'busybox-static-*' -exec cp '{}' "$ROOTFS/tmp/lx-apk/" \;
: >"$ROOTFS/tmp/lx-apk/repositories"
: >"$ROOTFS/etc/apk/repositories"
chroot "$ROOTFS" /bin/sh -c '/sbin/apk --no-network --repositories-file /tmp/lx-apk/repositories --no-cache add /tmp/lx-apk/*.apk'

python3 - "$ROOTFS/etc/shadow" <<'PY'
import os
import sys
from pathlib import Path

path = Path(sys.argv[1])
rows = path.read_text(encoding="ascii").splitlines()
found = False
for index, row in enumerate(rows):
    fields = row.split(":")
    if fields[0] == "root":
        if found or len(fields) < 2:
            raise SystemExit("Invalid or duplicate root account in Alpine rootfs")
        fields[1] = "!"
        rows[index] = ":".join(fields)
        found = True
if not found:
    raise SystemExit("Alpine rootfs has no root account")
path.write_text("\n".join(rows) + "\n", encoding="ascii")
os.chmod(path, 0o600)
PY

mkdir -p "$ROOTFS/etc/lx-rescue/pki" "$ROOTFS/etc/udhcpc" "$ROOTFS/etc/init.d" "$ROOTFS/etc/dropbear" "$ROOTFS/root"
: >"$ROOTFS/etc/lx-rescue/pki/ca.pem"
install -m 0644 "$ROOT/configs/alpine-modules.txt" "$ROOTFS/etc/lx-rescue/modules"
install -m 0755 "$ROOT/board/lx-rescue/init" "$ROOTFS/init"
install -m 0644 "$ROOT/board/lx-rescue/inittab" "$ROOTFS/etc/inittab"
install -m 0755 "$ROOT/board/lx-rescue/rcS" "$ROOTFS/etc/init.d/rcS"
install -m 0755 "$ROOT/board/lx-rescue/udhcpc.script" "$ROOTFS/etc/udhcpc/lx-rescue.script"
install -m 0755 "$ROOT/board/lx-rescue/discovery-agent" "$ROOTFS/usr/sbin/lx-rescue-discovery-agent"
printf 'lx-rescue\n' >"$ROOTFS/etc/hostname"
printf '127.0.0.1 localhost lx-rescue\n::1 localhost\n' >"$ROOTFS/etc/hosts"
printf 'LX-Rescue 0.1.0\nDeployment-specific root/password SSH starts after DHCP.\n' >"$ROOTFS/etc/motd"
chmod 0700 "$ROOTFS/root"

python3 "$ROOT/scripts/select-alpine-modules.py" \
	--source-root "$MODULE_SOURCE" \
	--firmware-root "$FIRMWARE_SOURCE" \
	--dest-root "$ROOTFS/lib/modules/$KERNEL_RELEASE" \
	--module-list "$ROOT/configs/alpine-modules.txt"
chroot "$ROOTFS" /sbin/depmod -a "$KERNEL_RELEASE"
chroot "$ROOTFS" /sbin/modprobe -S "$KERNEL_RELEASE" --show-depends e1000 | grep -Fq '/kernel/drivers/net/ethernet/intel/e1000/e1000.ko'
chroot "$ROOTFS" /sbin/modprobe -S "$KERNEL_RELEASE" --show-depends pcnet32 | grep -Fq '/kernel/drivers/net/ethernet/amd/pcnet32.ko'
chroot "$ROOTFS" /sbin/modprobe -S "$KERNEL_RELEASE" --show-depends vmxnet3 | grep -Fq '/kernel/drivers/net/vmxnet3/vmxnet3.ko'
chroot "$ROOTFS" /sbin/modprobe -S "$KERNEL_RELEASE" --show-depends virtio_net | grep -Fq '/kernel/drivers/net/virtio_net.ko'
python3 "$ROOT/scripts/generate-license-inventory.py" --rootfs "$ROOTFS"

python3 - "$ROOTFS" <<'PY'
from pathlib import Path
import shutil
import sys

root = Path(sys.argv[1]).resolve()
for relative in ("tmp/lx-apk", "etc/apk", "var/cache/apk", "lib/apk"):
    path = root / relative
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    elif path.exists() or path.is_symlink():
        path.unlink()
for path in root.glob("lib/libapk.so*"):
    path.unlink()
for relative in ("sbin/apk", "usr/bin/apk", "usr/sbin/apk"):
    path = root / relative
    if path.exists() or path.is_symlink():
        path.unlink()
resolv = root / "etc/resolv.conf"
if resolv.is_symlink():
    resolv.unlink()
elif resolv.exists():
    resolv.write_text("", encoding="ascii")
PY

cp "$KERNEL" "$ARTIFACTS/bzImage"
cp "$RELEASE_DIR/config-6.18.60-0-lts" "$ROOT/configs/alpine-kernel.config"
mkdir -p "$ROOTFS/proc" "$ROOTFS/sys" "$ROOTFS/dev" "$ROOTFS/tmp" "$ROOTFS/run"
RAW_INITRAMFS=$(mktemp "$BUILD/initramfs.XXXXXX.cpio.gz")
(cd "$ROOTFS" && find . -print0 | LC_ALL=C sort -z | cpio --null --quiet --reproducible --owner=0:0 -o -H newc | gzip -n -1) >"$RAW_INITRAMFS"
python3 "$ROOT/scripts/initramfs-image.py" lock --input "$RAW_INITRAMFS" --output "$ARTIFACTS/initramfs.cpio.gz"
printf '%s\n' "$ROOTFS" >"$BUILD/alpine-rootfs-active"

{
	printf 'LX-Rescue prebuilt Alpine assembly\nRelease: Alpine Linux 3.24.4 x86_64\nKernel: %s\n' "$KERNEL_RELEASE"
	printf 'Netboot SHA-256: %s\n' "$(sha256sum "$NETBOOT" | awk '{print $1}')"
	printf 'Mini-rootfs SHA-256: %s\n' "$(sha256sum "$MINIROOTFS" | awk '{print $1}')"
	printf 'Kernel bytes: %s\nInitramfs bytes: %s\n' "$(stat -c %s "$ARTIFACTS/bzImage")" "$(stat -c %s "$ARTIFACTS/initramfs.cpio.gz")"
} >"$ROOT/reports/alpine-assembly.txt"

if [[ -n "${SUDO_UID:-}" && -n "${SUDO_GID:-}" ]]; then
	chown "$SUDO_UID:$SUDO_GID" "$ARTIFACTS/bzImage" "$ARTIFACTS/initramfs.cpio.gz" "$ROOT/configs/alpine-kernel.config" "$ROOT/reports/alpine-assembly.txt" "$BUILD/alpine-rootfs-active"
fi
du -h "$ARTIFACTS/bzImage" "$ARTIFACTS/initramfs.cpio.gz"
echo "Alpine kernel and locked initramfs assembled from signature-verified prebuilt components."

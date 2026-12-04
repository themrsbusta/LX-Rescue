#!/usr/bin/env bash
set -euo pipefail
umask 077

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd -P)
VERSION=${LX_RESCUE_VERSION:-0.2.1}
TFTP_ROOT=/srv/lx-rescue/tftp
WEB_ROOT=/srv/lx-rescue/www/lx-rescue/$VERSION
CONFIG_DIR=/etc/lx-rescue
INTERFACE=${LX_RESCUE_INTERFACE:-}
HTTP_PORT=${LX_RESCUE_HTTP_PORT:-8088}
HOSTKEY_PORT=${LX_RESCUE_HOSTKEY_PORT:-8445}

fail() { echo "LX-Rescue deployment: $*" >&2; exit 1; }
valid_port() { [[ "$1" =~ ^[0-9]{1,5}$ ]] && (( 10#$1 >= 1 && 10#$1 <= 65535 )); }

[[ "$(id -u)" -eq 0 ]] || fail "run through sudo."
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "invalid LX_RESCUE_VERSION."
[[ -n "$INTERFACE" ]] || fail "set LX_RESCUE_INTERFACE to the client-LAN interface."
[[ "$INTERFACE" =~ ^[A-Za-z0-9_.:-]+$ ]] || fail "invalid interface name."
valid_port "$HTTP_PORT" || fail "invalid LX_RESCUE_HTTP_PORT."
valid_port "$HOSTKEY_PORT" || fail "invalid LX_RESCUE_HOSTKEY_PORT."
ip link show dev "$INTERFACE" >/dev/null 2>&1 || fail "interface $INTERFACE does not exist."

ADDRESS_CIDR=$(ip -4 -o addr show dev "$INTERFACE" scope global | awk 'NR == 1 {print $4}')
[[ -n "$ADDRESS_CIDR" ]] || fail "$INTERFACE has no global IPv4 address."
HOST_IP=${ADDRESS_CIDR%%/*}
NETWORK_ADDRESS=$(python3 - "$ADDRESS_CIDR" <<'PY'
import ipaddress
import sys
print(ipaddress.ip_interface(sys.argv[1]).network.network_address)
PY
)

for artifact in "$ROOT/artifacts/bzImage" "$ROOT/artifacts/initramfs.cpio.gz"; do
	[[ -s "$artifact" ]] || fail "missing release artifact: $artifact"
done
gzip -t "$ROOT/artifacts/initramfs.cpio.gz"
[[ -s "$ROOT/vendor/ipxe/2.0.0/bin/undionly.kpxe" && -s "$ROOT/vendor/ipxe/2.0.0/bin/snponly.efi" ]] || fail "missing pinned iPXE binaries."
(cd "$ROOT/vendor/ipxe/2.0.0" && sha256sum -c SHA256SUMS)

"$ROOT/scripts/create-pxe-pki.sh"
"$ROOT/scripts/generate-credentials.py" "$ROOT/private/ssh-root-password"
chmod 0600 "$ROOT/private/ssh-root-password"

RUNTIME_TMP=$(mktemp -d /run/lx-rescue-deploy.XXXXXX)
trap 'rm -rf "$RUNTIME_TMP"' EXIT
python3 "$ROOT/scripts/initramfs-image.py" personalize \
	--input "$ROOT/artifacts/initramfs.cpio.gz" \
	--output "$RUNTIME_TMP/initramfs.cpio.gz" \
	--password-file "$ROOT/private/ssh-root-password" \
	--ca-file "$ROOT/certs/lx-rescue-ca.pem"

if ! command -v /usr/sbin/dnsmasq >/dev/null 2>&1; then
	apt-get install -y --no-install-recommends dnsmasq-base
fi
command -v systemd-analyze >/dev/null 2>&1 || fail "systemd-analyze is required to validate service units."

mkdir -p "$TFTP_ROOT" "$WEB_ROOT" "$CONFIG_DIR" /usr/local/libexec
getent group lxrescue-keys >/dev/null || groupadd --system lxrescue-keys
getent passwd lx-rescue-keyd >/dev/null || useradd --system --gid lxrescue-keys --home-dir /nonexistent --shell /usr/sbin/nologin lx-rescue-keyd
install -d -o root -g lxrescue-keys -m 0750 /etc/lx-rescue/pki
install -d -o lx-rescue-keyd -g lxrescue-keys -m 0750 /var/lib/lx-rescue/discovery
install -m 0644 "$ROOT/artifacts/bzImage" "$WEB_ROOT/bzImage"
install -m 0644 "$RUNTIME_TMP/initramfs.cpio.gz" "$WEB_ROOT/initramfs.cpio.gz"

sed -e "s/@HOST_IP@/$HOST_IP/g" \
	-e "s/@HTTP_PORT@/$HTTP_PORT/g" \
	-e "s/@HOSTKEY_PORT@/$HOSTKEY_PORT/g" \
	-e "s/@VERSION@/$VERSION/g" \
	"$ROOT/pxe/boot.ipxe" >"$RUNTIME_TMP/boot.ipxe"
grep -Fq "set base http://$HOST_IP:$HTTP_PORT/lx-rescue/$VERSION" "$RUNTIME_TMP/boot.ipxe"
grep -Fq "lxrescue.server=$HOST_IP lxrescue.port=$HOSTKEY_PORT" "$RUNTIME_TMP/boot.ipxe"
grep -Fq 'kernel ${base}/bzImage' "$RUNTIME_TMP/boot.ipxe"
grep -Fq 'initrd ${base}/initramfs.cpio.gz' "$RUNTIME_TMP/boot.ipxe"
! grep -Eq '@HOST_|@HTTP_PORT@|@HOSTKEY_PORT@|@VERSION@' "$RUNTIME_TMP/boot.ipxe"
install -m 0644 "$RUNTIME_TMP/boot.ipxe" "$TFTP_ROOT/boot.ipxe"
install -m 0644 "$RUNTIME_TMP/boot.ipxe" "$TFTP_ROOT/autoexec.ipxe"
install -m 0644 "$RUNTIME_TMP/boot.ipxe" "$WEB_ROOT/boot.ipxe"

# The LAN DHCP server may still advertise a versioned boot.ipxe URL from an
# earlier deployment. Keep those paths as global compatibility aliases to the
# current version so a stale DHCP filename cannot boot an obsolete initramfs.
for compatibility_boot in /srv/lx-rescue/www/lx-rescue/*/boot.ipxe; do
	[[ -f "$compatibility_boot" ]] || continue
	install -m 0644 "$RUNTIME_TMP/boot.ipxe" "$compatibility_boot"
done

install -m 0755 "$ROOT/scripts/lx-rescue-hostkey.py" /usr/local/libexec/lx-rescue-hostkey.py
install -m 0644 "$ROOT/private/pki/server.crt" /etc/lx-rescue/pki/server.crt
install -m 0640 "$ROOT/private/pki/server.key" /etc/lx-rescue/pki/server.key
chown root:lxrescue-keys /etc/lx-rescue/pki/server.key
install -m 0644 "$ROOT/certs/lx-rescue-ca.pem" /etc/lx-rescue/pki/ca.crt
cat >"$RUNTIME_TMP/host.env" <<EOF
LX_RESCUE_BIND_IP=$HOST_IP
LX_RESCUE_INTERFACE=$INTERFACE
LX_RESCUE_HTTP_PORT=$HTTP_PORT
LX_RESCUE_HOSTKEY_PORT=$HOSTKEY_PORT
EOF
HOST_CONFIG_CHANGED=0
if ! cmp -s "$RUNTIME_TMP/host.env" "$CONFIG_DIR/host.env" 2>/dev/null; then
	install -m 0644 "$RUNTIME_TMP/host.env" "$CONFIG_DIR/host.env"
	HOST_CONFIG_CHANGED=1
fi

IPXE_BINARIES="$ROOT/vendor/ipxe/2.0.0/bin"
install -m 0644 "$IPXE_BINARIES/undionly.kpxe" "$TFTP_ROOT/undionly.kpxe"
install -m 0644 "$IPXE_BINARIES/snponly.efi" "$TFTP_ROOT/snponly.efi"
install -m 0644 "$IPXE_BINARIES/snponly.efi" "$WEB_ROOT/snponly.efi"
chmod 0755 /srv/lx-rescue /srv/lx-rescue/tftp /srv/lx-rescue/www
chmod 0755 /srv/lx-rescue/www/lx-rescue "$WEB_ROOT"

sed -e "s/@INTERFACE@/$INTERFACE/g" \
	-e "s/@NETWORK_ADDRESS@/$NETWORK_ADDRESS/g" \
	-e "s/@HOST_IP@/$HOST_IP/g" \
	-e "s/@HTTP_PORT@/$HTTP_PORT/g" \
	-e "s/@VERSION@/$VERSION/g" \
	"$ROOT/deployment/dnsmasq-lx-rescue.conf" >"$CONFIG_DIR/dnsmasq.conf"
chmod 0644 "$CONFIG_DIR/dnsmasq.conf"
! grep -Eq '@INTERFACE@|@NETWORK_ADDRESS@|@HOST_IP@|@HTTP_PORT@|@VERSION@' "$CONFIG_DIR/dnsmasq.conf"

install -m 0644 "$ROOT/deployment/lx-rescue-pxe-proxy.service" /etc/systemd/system/lx-rescue-pxe-proxy.service
install -m 0644 "$ROOT/deployment/lx-rescue-http.service" /etc/systemd/system/lx-rescue-http.service
install -m 0644 "$ROOT/deployment/lx-rescue-hostkey.service" /etc/systemd/system/lx-rescue-hostkey.service
install -m 0755 "$ROOT/scripts/lx-rescue-http" /usr/local/libexec/lx-rescue-http

/usr/sbin/dnsmasq --test --conf-file="$CONFIG_DIR/dnsmasq.conf"
systemd-analyze verify /etc/systemd/system/lx-rescue-pxe-proxy.service /etc/systemd/system/lx-rescue-http.service /etc/systemd/system/lx-rescue-hostkey.service
systemctl daemon-reload
systemctl enable --now lx-rescue-http.service lx-rescue-pxe-proxy.service lx-rescue-hostkey.service
if [[ "$HOST_CONFIG_CHANGED" -eq 1 ]]; then
	systemctl restart lx-rescue-http.service
fi
systemctl restart lx-rescue-hostkey.service
systemctl restart lx-rescue-pxe-proxy.service
systemctl is-active --quiet lx-rescue-http.service
systemctl is-active --quiet lx-rescue-pxe-proxy.service
systemctl is-active --quiet lx-rescue-hostkey.service

printf 'PXE proxy bound to %s on %s; the existing DHCP server remains authoritative.\n' "$INTERFACE" "$ADDRESS_CIDR"
printf 'HTTP image URL: http://%s:%s/lx-rescue/%s/\n' "$HOST_IP" "$HTTP_PORT" "$VERSION"
printf 'TLS discovery-only endpoint: https://lx-rescue-pxe:%s on %s.\n' "$HOSTKEY_PORT" "$HOST_IP"
printf 'Deployment root password is stored in %s (mode 0600).\n' "$ROOT/private/ssh-root-password"
printf 'Root/password SSH is ready at boot; discovery is informational and never gates SSH.\n'

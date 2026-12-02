#!/usr/bin/env bash
set -euo pipefail

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd -P)
PRIVATE="$ROOT/private/pki"
PUBLIC="$ROOT/certs"

mkdir -p "$PRIVATE" "$PUBLIC"
chmod 0700 "$ROOT/private" "$PRIVATE"
chmod 0755 "$PUBLIC"
umask 077

if [[ ! -s "$PRIVATE/ca.key" && ! -e "$PRIVATE/ca.crt" ]]; then
	openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -sha256 -days 3650 \
		-subj "/CN=LX-Rescue Private CA" \
		-addext "basicConstraints=critical,CA:TRUE" \
		-addext "keyUsage=critical,keyCertSign,cRLSign" \
		-keyout "$PRIVATE/ca.key" -out "$PRIVATE/ca.crt"
fi

if [[ ! -s "$PRIVATE/server.key" && ! -e "$PRIVATE/server.crt" ]]; then
	openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -sha256 \
		-subj "/CN=lx-rescue-pxe" \
		-keyout "$PRIVATE/server.key" -out "$PRIVATE/server.csr"
	cat >"$PRIVATE/server.ext" <<'EOF'
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature
extendedKeyUsage=serverAuth
subjectAltName=DNS:lx-rescue-pxe
EOF
	openssl x509 -req -in "$PRIVATE/server.csr" -CA "$PRIVATE/ca.crt" -CAkey "$PRIVATE/ca.key" \
		-CAcreateserial -days 825 -sha256 -extfile "$PRIVATE/server.ext" -out "$PRIVATE/server.crt"
fi

[[ -s "$PRIVATE/ca.key" && -s "$PRIVATE/ca.crt" && -s "$PRIVATE/server.key" && -s "$PRIVATE/server.crt" ]] || {
	echo "Incomplete private PXE TLS credentials; inspect $PRIVATE" >&2
	exit 1
}

chmod 0600 "$PRIVATE/ca.key" "$PRIVATE/server.key"
chmod 0644 "$PRIVATE/ca.crt" "$PRIVATE/server.crt"
install -m 0644 "$PRIVATE/ca.crt" "$PUBLIC/lx-rescue-ca.pem"
openssl verify -CAfile "$PRIVATE/ca.crt" "$PRIVATE/server.crt"
openssl x509 -in "$PRIVATE/server.crt" -noout -subject -ext subjectAltName

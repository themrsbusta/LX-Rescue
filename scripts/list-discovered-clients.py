#!/usr/bin/env python3
"""List HTTPS boot callbacks collected from LX-Rescue clients."""

import argparse
import json
import os
from pathlib import Path


DEFAULT_FILE = Path("/var/lib/lx-rescue/discovery/clients.json")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", type=Path, default=DEFAULT_FILE, help=argparse.SUPPRESS)
    parser.add_argument("--json", action="store_true", help="print the discovery records as JSON")
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise SystemExit("Run with sudo to read the protected discovery report.")
    try:
        document = json.loads(args.file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise SystemExit(f"Could not read discovery report: {args.file}") from error
    if (
        not isinstance(document, dict)
        or document.get("schema_version") != 1
        or not isinstance(document.get("clients"), dict)
    ):
        raise SystemExit("Discovery report has an unsupported format.")
    clients = document["clients"]
    if args.json:
        print(json.dumps(clients, indent=2, sort_keys=True))
        return 0
    if not clients:
        print("No LX-Rescue client callbacks have been received.")
        return 0
    print(f"{'MAC':17} {'CLIENT IP':15} {'FROM':15} {'HOSTNAME':22} {'SSH FINGERPRINT':52} KEY TRUST")
    for mac, record in sorted(clients.items()):
        if not isinstance(record, dict):
            continue
        key_trust = "UNVERIFIED" if record.get("ssh_host_key_verified") is False else "UNKNOWN"
        print(
            f"{mac:17} {record.get('ip', '?'):15} {record.get('callback_source_ip', '?'):15} "
            f"{record.get('hostname', '?')[:22]:22} {record.get('ssh_fingerprint', '?'):52} {key_trust}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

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
    print(f"{'MAC':17} {'IP':15} {'HOSTNAME':22} {'SSH FINGERPRINT':52} PURPOSE")
    for mac, record in sorted(clients.items()):
        if not isinstance(record, dict):
            continue
        print(
            f"{mac:17} {record.get('ip', '?'):15} {record.get('hostname', '?')[:22]:22} "
            f"{record.get('ssh_fingerprint', '?'):52} {record.get('purpose', 'discovery_only')}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

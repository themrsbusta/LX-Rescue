#!/usr/bin/env python3
"""Create a one-time random root password without displaying it."""

import os
import secrets
import sys
from pathlib import Path


path = Path(sys.argv[1])
path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
os.chmod(path.parent, 0o700)

try:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
except FileExistsError:
    raise SystemExit(0)

with os.fdopen(fd, "wb") as stream:
    stream.write(secrets.token_urlsafe(32).encode("ascii") + b"\n")
os.chmod(path, 0o600)

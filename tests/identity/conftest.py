"""The identity collection's controller plugins, through Ansible's collection loader."""

from __future__ import annotations

import os
from pathlib import Path

from collection_loader import init_collections

ROOT = Path(__file__).resolve().parents[2]
# Ansible writes its local temp at import time; the Makefile points it here as well.
os.environ.setdefault("ANSIBLE_LOCAL_TEMP", str(ROOT / ".cache" / "ansible-tmp"))
init_collections()

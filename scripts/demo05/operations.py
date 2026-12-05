#!/usr/bin/env python3
"""DEMO05 supervised wrappers. Plan/packets are not permission to mutate hosted state."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from scripts.demo05.operations.cli import main

if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (Exception, KeyboardInterrupt):
        print('STOP: private operational check failed. No automatic retry; privately reconcile exact request/ledger.',file=sys.stderr)
        raise SystemExit(2)

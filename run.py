#!/usr/bin/env python3
"""Run MustardOS Theme Studio from a source checkout: python run.py [theme.muxthm]"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from mustard_studio.app import main  # noqa: E402

raise SystemExit(main())

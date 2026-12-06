"""Resolve existing input/output locations independently of the working directory."""

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]

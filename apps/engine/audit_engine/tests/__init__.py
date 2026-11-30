"""Audit tests. Importing a test module registers it via @register.

Add new tests here so they self-register when audit_engine is imported.
"""

from audit_engine.tests import benford, duplicates, gaps  # noqa: F401

__all__ = ["benford", "duplicates", "gaps"]

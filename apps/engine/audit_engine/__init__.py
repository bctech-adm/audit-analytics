"""audit_engine: pure core for the audit-analytics platform.

Import tests so they self-register in the registry.
"""

from audit_engine import tests  # noqa: F401  (triggers @register side effects)
from audit_engine.engine import run_audit

__all__ = ["run_audit"]

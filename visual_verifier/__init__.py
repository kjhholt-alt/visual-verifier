"""visual-verifier -- agent-callable web page verification.

Public API:
    verify(spec)        -> Result
    verify_url(url, expectations) -> Result
    Result.passed: bool
    Result.findings: list[Finding]
"""
from visual_verifier.expectations import (
    Expectation, ExpectText, ExpectSelectorCount, ExpectStatus,
    ExpectNoConsoleErrors, ExpectTitle,
)
from visual_verifier.core import verify, verify_url, Result, Finding, Spec

__version__ = "0.1.0"
__all__ = [
    "verify", "verify_url", "Result", "Finding", "Spec",
    "Expectation", "ExpectText", "ExpectSelectorCount", "ExpectStatus",
    "ExpectNoConsoleErrors", "ExpectTitle",
]

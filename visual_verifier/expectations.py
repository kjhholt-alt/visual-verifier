"""Expectation contract -- what 'verified' means.

An Expectation is a runnable predicate against a rendered page. Returns
a Finding with pass/fail + evidence. Each Expectation type knows how to
serialize/deserialize itself from the JSON spec format.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


# Each expectation kind has a registered loader, so JSON specs can use
# {"kind": "expect_text", "needle": "..."} without needing imports.
_REGISTRY: dict[str, type] = {}


def register(kind: str):
    def deco(cls):
        _REGISTRY[kind] = cls
        cls.kind = kind
        return cls
    return deco


def from_dict(d: dict) -> "Expectation":
    """Build the right Expectation subclass from a JSON dict."""
    kind = d.get("kind")
    if kind not in _REGISTRY:
        raise ValueError(f"unknown expectation kind: {kind!r} "
                         f"(known: {sorted(_REGISTRY)})")
    cls = _REGISTRY[kind]
    init_kwargs = {k: v for k, v in d.items() if k != "kind"}
    return cls(**init_kwargs)


@dataclass
class Expectation:
    """Base. Subclasses implement check(ctx) -> Finding."""
    kind: str = ""

    def check(self, ctx: dict) -> "Finding":
        raise NotImplementedError


@dataclass
class Finding:
    expectation_kind: str
    passed: bool
    summary: str
    detail: str = ""
    expected: Any = None
    actual: Any = None

    def to_dict(self) -> dict:
        return {
            "expectation_kind": self.expectation_kind,
            "passed": self.passed,
            "summary": self.summary,
            "detail": self.detail,
            "expected": self.expected,
            "actual": self.actual,
        }


# ============================================================
# Built-in expectations
# ============================================================


@register("expect_text")
@dataclass
class ExpectText(Expectation):
    """Page body must contain `needle` (case-sensitive by default)."""
    needle: str = ""
    case_sensitive: bool = True

    def check(self, ctx: dict) -> Finding:
        body = ctx.get("body", "")
        if not self.case_sensitive:
            present = self.needle.lower() in body.lower()
        else:
            present = self.needle in body
        return Finding(
            expectation_kind="expect_text",
            passed=present,
            summary=("found" if present else "missing") + f" '{self.needle[:60]}'",
            expected=self.needle,
            actual="(present)" if present else "(absent)",
        )


@register("expect_selector_count")
@dataclass
class ExpectSelectorCount(Expectation):
    """N elements matching `selector` must be present (==, >=, <= modes)."""
    selector: str = ""
    count: int = 1
    op: str = "=="  # ==, >=, <=, >, <

    def check(self, ctx: dict) -> Finding:
        page = ctx.get("page")
        if page is None:
            return Finding(
                expectation_kind="expect_selector_count",
                passed=False, summary="no page in ctx",
            )
        try:
            n = page.locator(self.selector).count()
        except Exception as err:
            return Finding(
                expectation_kind="expect_selector_count",
                passed=False, summary=f"selector eval failed: {err}",
                expected=self.selector,
            )
        ok = self._compare(n, self.count, self.op)
        return Finding(
            expectation_kind="expect_selector_count",
            passed=ok,
            summary=f"selector '{self.selector}' count={n} {self.op} {self.count}",
            expected=f"{self.op} {self.count}",
            actual=n,
        )

    @staticmethod
    def _compare(a: int, b: int, op: str) -> bool:
        return {
            "==": a == b, "!=": a != b,
            ">=": a >= b, "<=": a <= b,
            ">":  a >  b, "<":  a <  b,
        }.get(op, False)


@register("expect_status")
@dataclass
class ExpectStatus(Expectation):
    """HTTP response status must equal `code`."""
    code: int = 200

    def check(self, ctx: dict) -> Finding:
        actual = ctx.get("status")
        ok = actual == self.code
        return Finding(
            expectation_kind="expect_status",
            passed=ok,
            summary=f"status={actual} (expected {self.code})",
            expected=self.code,
            actual=actual,
        )


@register("expect_title")
@dataclass
class ExpectTitle(Expectation):
    """Page title must contain `needle` (substring match)."""
    needle: str = ""

    def check(self, ctx: dict) -> Finding:
        title = ctx.get("title", "")
        ok = self.needle in title
        return Finding(
            expectation_kind="expect_title",
            passed=ok,
            summary=f"title contains '{self.needle}'",
            expected=self.needle,
            actual=title,
        )


@register("expect_no_console_errors")
@dataclass
class ExpectNoConsoleErrors(Expectation):
    """No JS console errors during page load.

    Optionally provide `ignore_substrings` to whitelist known-noise.
    """
    ignore_substrings: list[str] = field(default_factory=list)

    def check(self, ctx: dict) -> Finding:
        errs = ctx.get("console_errors", [])
        kept = [e for e in errs
                if not any(s in e for s in self.ignore_substrings)]
        ok = len(kept) == 0
        return Finding(
            expectation_kind="expect_no_console_errors",
            passed=ok,
            summary=("no console errors" if ok else
                     f"{len(kept)} console error(s)"),
            expected=0,
            actual=kept[:5],  # cap evidence
        )


def list_kinds() -> list[str]:
    return sorted(_REGISTRY)

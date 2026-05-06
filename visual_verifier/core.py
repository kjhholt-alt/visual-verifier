"""Core verifier -- render a URL with Playwright, run expectations.

The Result is JSON-serializable. Pass --emit-status-spec to also write
a status-spec/v1 doc to ~/.operator/data/status/visual-verifier-<slug>.json
so verifier health surfaces in the home morning briefing.
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from visual_verifier.expectations import (
    Expectation, Finding, from_dict as expectation_from_dict,
)


@dataclass
class Spec:
    name: str
    url: str
    expectations: list[Expectation] = field(default_factory=list)
    viewport_width: int = 1440
    viewport_height: int = 900
    nav_timeout_ms: int = 20_000
    settle_ms: int = 1500              # post-load delay for SPAs
    wait_until: str = "networkidle"     # passed to Playwright goto
    screenshot_path: Optional[str] = None
    user_agent: Optional[str] = None
    extra_http_headers: dict[str, str] = field(default_factory=dict)


@dataclass
class Result:
    spec_name: str
    url: str
    started_at: str
    finished_at: str
    duration_ms: int
    title: str
    status: Optional[int]
    passed: bool
    findings: list[Finding] = field(default_factory=list)
    screenshot_path: Optional[str] = None
    error: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "spec_name": self.spec_name,
            "url": self.url,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "duration_ms": self.duration_ms,
            "title": self.title,
            "status": self.status,
            "passed": self.passed,
            "findings": [f.to_dict() for f in self.findings],
            "screenshot_path": self.screenshot_path,
            "error": self.error,
        }


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _slug(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-").lower()
    return s or "verifier"


def verify(spec: Spec) -> Result:
    """Run a spec end-to-end. Returns a Result, never raises."""
    started = _now_iso()
    t0 = time.monotonic()

    findings: list[Finding] = []
    title = ""
    status: Optional[int] = None
    err: Optional[str] = None
    shot: Optional[str] = None

    try:
        # Lazy import so the package itself loads even if Playwright isn't
        # installed -- only verify() needs it.
        from playwright.sync_api import sync_playwright, Error as PWError
    except ImportError as e:
        return Result(
            spec_name=spec.name, url=spec.url,
            started_at=started, finished_at=_now_iso(), duration_ms=0,
            title="", status=None, passed=False, findings=[],
            error=f"playwright not installed: {e}. "
                  f"`pip install playwright && playwright install chromium`",
        )

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context_kwargs = {
                "viewport": {"width": spec.viewport_width, "height": spec.viewport_height},
            }
            if spec.user_agent:
                context_kwargs["user_agent"] = spec.user_agent
            if spec.extra_http_headers:
                context_kwargs["extra_http_headers"] = spec.extra_http_headers
            ctx_browser = browser.new_context(**context_kwargs)
            page = ctx_browser.new_page()

            console_errors: list[str] = []
            page.on("console", lambda msg: (
                console_errors.append(f"{msg.type}: {msg.text}")
                if msg.type in ("error",) else None
            ))
            page.on("pageerror", lambda exc: console_errors.append(f"pageerror: {exc}"))

            response = None
            try:
                response = page.goto(
                    spec.url,
                    wait_until=spec.wait_until,
                    timeout=spec.nav_timeout_ms,
                )
            except PWError as nav_err:
                err = f"navigation failed: {nav_err}"

            if spec.settle_ms > 0:
                page.wait_for_timeout(spec.settle_ms)

            try:
                title = page.title()
                body = page.content()
                status = response.status if response else None
            except Exception as ee:
                err = err or f"post-load read failed: {ee}"
                body = ""

            ctx = {
                "page": page,
                "title": title,
                "body": body,
                "status": status,
                "console_errors": console_errors,
            }

            for exp in spec.expectations:
                try:
                    findings.append(exp.check(ctx))
                except Exception as exc:
                    findings.append(Finding(
                        expectation_kind=getattr(exp, "kind", "?"),
                        passed=False,
                        summary=f"expectation crashed: {exc}",
                    ))

            if spec.screenshot_path:
                shot_path = Path(spec.screenshot_path)
                shot_path.parent.mkdir(parents=True, exist_ok=True)
                try:
                    page.screenshot(path=str(shot_path), full_page=True)
                    shot = str(shot_path)
                except Exception as se:
                    err = err or f"screenshot failed: {se}"

            browser.close()
    except Exception as outer:
        err = f"verifier crashed: {outer}"

    finished = _now_iso()
    duration = int((time.monotonic() - t0) * 1000)
    passed = (err is None) and all(f.passed for f in findings)

    return Result(
        spec_name=spec.name,
        url=spec.url,
        started_at=started,
        finished_at=finished,
        duration_ms=duration,
        title=title,
        status=status,
        passed=passed,
        findings=findings,
        screenshot_path=shot,
        error=err,
    )


def verify_url(url: str, *, expect_text: Optional[list[str]] = None,
               expect_title: Optional[str] = None,
               name: Optional[str] = None) -> Result:
    """Convenience: build a quick spec from a URL + a few text expectations."""
    from visual_verifier.expectations import ExpectText, ExpectTitle
    exps: list[Expectation] = []
    for t in expect_text or []:
        exps.append(ExpectText(needle=t))
    if expect_title:
        exps.append(ExpectTitle(needle=expect_title))
    spec = Spec(name=name or url, url=url, expectations=exps)
    return verify(spec)


def spec_from_dict(d: dict) -> Spec:
    """Build a Spec from a JSON dict (the spec file format)."""
    raw_exps = d.get("expectations", []) or []
    exps = [expectation_from_dict(e) for e in raw_exps]
    return Spec(
        name=d.get("name", "(unnamed)"),
        url=d["url"],
        expectations=exps,
        viewport_width=int(d.get("viewport_width", 1440)),
        viewport_height=int(d.get("viewport_height", 900)),
        nav_timeout_ms=int(d.get("nav_timeout_ms", 20_000)),
        settle_ms=int(d.get("settle_ms", 1500)),
        wait_until=d.get("wait_until", "networkidle"),
        screenshot_path=d.get("screenshot_path"),
        user_agent=d.get("user_agent"),
        extra_http_headers=d.get("extra_http_headers", {}) or {},
    )


# ============================================================
# Status-spec/v1 emission (so verifier feeds portfolio_health)
# ============================================================

STATUS_SPEC_VERSION = "status-spec/v1"


def emit_status_spec(result: Result, *,
                     status_dir: Optional[Path] = None) -> Path:
    """Write a status-spec/v1 doc summarizing this result.

    Path: <status_dir>/visual-verifier-<spec_slug>.json
    Defaults status_dir to OPERATOR_STATUS_DIR or ~/.operator/data/status.
    """
    if status_dir is None:
        env = os.environ.get("OPERATOR_STATUS_DIR")
        status_dir = Path(env) if env else Path.home() / ".operator" / "data" / "status"

    slug = "visual-verifier-" + _slug(result.spec_name)
    target = status_dir / f"{slug}.json"
    target.parent.mkdir(parents=True, exist_ok=True)

    health = "green" if result.passed else "red"
    fail_count = sum(1 for f in result.findings if not f.passed)
    pass_count = len(result.findings) - fail_count
    summary = (
        f"{result.spec_name}: {pass_count}/{len(result.findings)} expectations passed"
        if result.findings
        else f"{result.spec_name}: rendered ok" if result.passed
        else f"{result.spec_name}: {result.error or 'failed'}"
    )

    doc = {
        "schema_version": STATUS_SPEC_VERSION,
        "project": slug,
        "ts": result.finished_at,
        "health": health,
        "summary": summary[:280],
        "subsystems": [
            {
                "name": f.expectation_kind,
                "health": "green" if f.passed else "red",
                "detail": f.summary[:512],
            }
            for f in result.findings
        ],
        "counters": {
            "expectations_total": len(result.findings),
            "expectations_passed": pass_count,
            "expectations_failed": fail_count,
            "duration_ms": result.duration_ms,
        },
        "last_event": {
            "ts": result.finished_at,
            "type": "verify.run.completed",
            "summary": summary[:280],
        },
        "extensions": {
            "visual_verifier": {
                "url": result.url,
                "title": result.title,
                "http_status": result.status,
                "screenshot_path": result.screenshot_path,
            },
        },
    }

    payload = json.dumps(doc, ensure_ascii=False, indent=2)
    # Atomic write via tmp+rename
    tmp = target.with_suffix(".tmp")
    tmp.write_text(payload, encoding="utf-8")
    tmp.replace(target)
    return target

"""Integration tests -- actually render fixture HTML via Playwright."""
from __future__ import annotations

from pathlib import Path
import json

import pytest

from visual_verifier.core import (
    verify, verify_url, spec_from_dict, emit_status_spec, Spec,
)
from visual_verifier.expectations import (
    ExpectText, ExpectTitle, ExpectSelectorCount, ExpectStatus,
    ExpectNoConsoleErrors,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _file_url(p: Path) -> str:
    """Convert a Path to a file:// URL (Playwright accepts these)."""
    return p.absolute().as_uri()


def test_render_good_page_passes_all_expectations():
    spec = Spec(
        name="good-page",
        url=_file_url(FIXTURES / "good_page.html"),
        expectations=[
            ExpectTitle(needle="Visual Verifier"),
            ExpectText(needle="AX02 Daily Briefing"),
            ExpectText(needle="$26.80M"),
            ExpectSelectorCount(selector="li.item", count=3, op="=="),
            ExpectNoConsoleErrors(),
        ],
    )
    result = verify(spec)
    assert result.passed, f"failures: {[f.summary for f in result.findings if not f.passed]}"
    assert all(f.passed for f in result.findings)


def test_render_bad_page_console_error_caught():
    spec = Spec(
        name="bad-page",
        url=_file_url(FIXTURES / "bad_page.html"),
        expectations=[ExpectNoConsoleErrors()],
    )
    result = verify(spec)
    assert not result.passed
    err_finding = next(f for f in result.findings
                       if f.expectation_kind == "expect_no_console_errors")
    assert not err_finding.passed


def test_missing_text_fails_cleanly():
    spec = Spec(
        name="text-missing",
        url=_file_url(FIXTURES / "good_page.html"),
        expectations=[ExpectText(needle="this is definitely not on the page xyz123")],
    )
    result = verify(spec)
    assert not result.passed
    assert len(result.findings) == 1
    assert not result.findings[0].passed


def test_selector_count_op_modes():
    spec = Spec(
        name="sel-modes",
        url=_file_url(FIXTURES / "good_page.html"),
        expectations=[
            ExpectSelectorCount(selector="li.item", count=3, op="=="),
            ExpectSelectorCount(selector="li.item", count=2, op=">="),
            ExpectSelectorCount(selector="li.item", count=5, op="<="),
            ExpectSelectorCount(selector="li.item", count=4, op="<"),
            ExpectSelectorCount(selector="li.item", count=2, op=">"),
        ],
    )
    result = verify(spec)
    assert result.passed
    assert len(result.findings) == 5


def test_unreachable_url_returns_failure_not_crash():
    spec = Spec(
        name="unreachable",
        url="http://127.0.0.1:1/does-not-exist",
        nav_timeout_ms=3_000,
        settle_ms=0,
        expectations=[ExpectText(needle="anything")],
    )
    result = verify(spec)
    assert not result.passed
    # error captured, not raised
    assert result.error is not None


def test_screenshot_written_when_path_specified(tmp_path: Path):
    out = tmp_path / "shot.png"
    spec = Spec(
        name="screenshot",
        url=_file_url(FIXTURES / "good_page.html"),
        expectations=[ExpectTitle(needle="Visual Verifier")],
        screenshot_path=str(out),
    )
    result = verify(spec)
    assert out.exists()
    assert result.screenshot_path == str(out)
    assert out.stat().st_size > 100


def test_spec_from_dict_round_trip():
    d = {
        "name": "x",
        "url": _file_url(FIXTURES / "good_page.html"),
        "expectations": [
            {"kind": "expect_title", "needle": "Visual"},
            {"kind": "expect_text", "needle": "AX02"},
        ],
    }
    spec = spec_from_dict(d)
    assert spec.name == "x"
    assert len(spec.expectations) == 2


def test_emit_status_spec_writes_valid_doc(tmp_path: Path):
    spec = Spec(
        name="emit-test",
        url=_file_url(FIXTURES / "good_page.html"),
        expectations=[ExpectTitle(needle="Visual")],
    )
    result = verify(spec)
    assert result.passed
    out = emit_status_spec(result, status_dir=tmp_path)
    assert out.exists()
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert doc["schema_version"] == "status-spec/v1"
    assert doc["health"] == "green"
    assert doc["project"].startswith("visual-verifier-")


def test_emit_status_spec_red_on_failure(tmp_path: Path):
    spec = Spec(
        name="emit-fail",
        url=_file_url(FIXTURES / "good_page.html"),
        expectations=[ExpectText(needle="this string is not present")],
    )
    result = verify(spec)
    assert not result.passed
    out = emit_status_spec(result, status_dir=tmp_path)
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert doc["health"] == "red"


def test_verify_url_convenience():
    result = verify_url(
        _file_url(FIXTURES / "good_page.html"),
        expect_text=["AX02", "$32.55M"],
        expect_title="Visual Verifier",
    )
    assert result.passed

"""Unit tests for expectation predicates -- no Playwright required."""
from __future__ import annotations

import pytest

from visual_verifier.expectations import (
    ExpectText, ExpectStatus, ExpectTitle, ExpectNoConsoleErrors,
    from_dict, list_kinds,
)


def test_expect_text_passes_when_present():
    f = ExpectText(needle="hello").check({"body": "say hello world"})
    assert f.passed
    assert "hello" in f.summary


def test_expect_text_fails_when_absent():
    f = ExpectText(needle="hello").check({"body": "goodbye"})
    assert not f.passed


def test_expect_text_case_sensitive_by_default():
    f = ExpectText(needle="HELLO").check({"body": "hello"})
    assert not f.passed


def test_expect_text_case_insensitive_when_set():
    f = ExpectText(needle="HELLO", case_sensitive=False).check({"body": "hello"})
    assert f.passed


def test_expect_status_pass():
    f = ExpectStatus(code=200).check({"status": 200})
    assert f.passed


def test_expect_status_fail():
    f = ExpectStatus(code=200).check({"status": 404})
    assert not f.passed
    assert f.actual == 404


def test_expect_title_substring_match():
    f = ExpectTitle(needle="AX02").check({"title": "AX02 Daily Briefing"})
    assert f.passed


def test_expect_title_fail():
    f = ExpectTitle(needle="AX02").check({"title": "Cockpit"})
    assert not f.passed


def test_expect_no_console_errors_passes_clean():
    f = ExpectNoConsoleErrors().check({"console_errors": []})
    assert f.passed


def test_expect_no_console_errors_fails_when_dirty():
    f = ExpectNoConsoleErrors().check({"console_errors": ["error: Uncaught X"]})
    assert not f.passed


def test_expect_no_console_errors_ignore_substrings():
    f = ExpectNoConsoleErrors(ignore_substrings=["use_container_width"]).check({
        "console_errors": ["warning: use_container_width is deprecated"],
    })
    assert f.passed


def test_from_dict_round_trip_expect_text():
    e = from_dict({"kind": "expect_text", "needle": "x"})
    assert isinstance(e, ExpectText)
    assert e.needle == "x"


def test_from_dict_unknown_kind_raises():
    with pytest.raises(ValueError):
        from_dict({"kind": "expect_unicorn"})


def test_list_kinds_returns_known_set():
    kinds = list_kinds()
    assert "expect_text" in kinds
    assert "expect_status" in kinds
    assert "expect_no_console_errors" in kinds

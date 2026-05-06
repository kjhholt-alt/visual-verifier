"""visual-verifier CLI."""
from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except (AttributeError, io.UnsupportedOperation):
    pass

from visual_verifier.core import (
    verify, verify_url, spec_from_dict, emit_status_spec, Spec,
)
from visual_verifier.expectations import ExpectText, ExpectTitle, ExpectNoConsoleErrors


def _print_result(r) -> None:
    sym = "PASS" if r.passed else "FAIL"
    print(f"  [{sym}] {r.spec_name}  ({r.duration_ms}ms)")
    print(f"         url={r.url}")
    print(f"         title={r.title!r}  status={r.status}")
    if r.error:
        print(f"         ERROR: {r.error}")
    for f in r.findings:
        ssym = "  ok" if f.passed else "FAIL"
        print(f"         [{ssym}] {f.expectation_kind:<24} {f.summary}")
        if not f.passed and f.expected is not None:
            print(f"                expected: {f.expected!r}")
            print(f"                actual:   {f.actual!r}")
    if r.screenshot_path:
        print(f"         screenshot: {r.screenshot_path}")


def cmd_check(args) -> int:
    exps = []
    for t in (args.expect_text or []):
        exps.append(ExpectText(needle=t))
    if args.expect_title:
        exps.append(ExpectTitle(needle=args.expect_title))
    if args.expect_no_console_errors:
        exps.append(ExpectNoConsoleErrors())
    spec = Spec(
        name=args.name or args.url,
        url=args.url,
        expectations=exps,
        screenshot_path=args.screenshot,
        settle_ms=args.settle,
        nav_timeout_ms=args.timeout,
    )
    result = verify(spec)
    if args.json:
        print(json.dumps(result.to_dict(), indent=2, default=str))
    else:
        _print_result(result)
    if args.emit_status_spec:
        path = emit_status_spec(result)
        if not args.json:
            print(f"         status-spec emitted: {path}")
    return 0 if result.passed else 1


def cmd_run_spec(args) -> int:
    spec_path = Path(args.spec)
    raw = json.loads(spec_path.read_text(encoding="utf-8"))
    # Allow a list of specs or a single spec
    specs = raw if isinstance(raw, list) else [raw]
    overall_pass = True
    results = []
    for d in specs:
        spec = spec_from_dict(d)
        r = verify(spec)
        results.append(r)
        overall_pass &= r.passed
        if not args.json:
            _print_result(r)
        if args.emit_status_spec:
            emit_status_spec(r)
    if args.json:
        print(json.dumps([r.to_dict() for r in results], indent=2, default=str))
    return 0 if overall_pass else 1


def main() -> int:
    p = argparse.ArgumentParser(
        prog="visual-verifier",
        description="Render a page with headless Chromium and run expectations.",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("check", help="Quick one-off check from CLI flags")
    c.add_argument("url")
    c.add_argument("--name")
    c.add_argument("--expect-text", action="append",
                   help="String must appear on page (repeatable)")
    c.add_argument("--expect-title", help="Substring of <title>")
    c.add_argument("--expect-no-console-errors", action="store_true")
    c.add_argument("--screenshot", help="Save full-page PNG to this path")
    c.add_argument("--settle", type=int, default=1500,
                   help="Wait this many ms after load before checking (SPA settle)")
    c.add_argument("--timeout", type=int, default=20_000,
                   help="Navigation timeout ms")
    c.add_argument("--json", action="store_true")
    c.add_argument("--emit-status-spec", action="store_true",
                   help="Also write a status-spec/v1 doc to ~/.operator/data/status")
    c.set_defaults(func=cmd_check)

    rs = sub.add_parser("run-spec", help="Run a JSON spec file (single spec or list)")
    rs.add_argument("spec")
    rs.add_argument("--json", action="store_true")
    rs.add_argument("--emit-status-spec", action="store_true")
    rs.set_defaults(func=cmd_run_spec)

    args = p.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())

# visual-verifier

> Agent-callable web page verification with Playwright.
> The fix for **"agent claims it works but didn't actually look."**

## Why

Every agent in a fleet builds something visual (HTML pages, Streamlit apps, dashboards, PDFs) and then says "shipped/done" without rendering and inspecting the output. This causes silent regressions. `visual-verifier` is the missing primitive: any agent can call it before declaring done, the result is structured pass/fail with evidence, and a status-spec/v1 doc is emitted so verifier health surfaces in the fleet's morning briefing.

Built because Chrome MCP browser automation goes into "Frame ID 0 error" states that no recovery clears, leaving agents unable to verify their own UI work. This tool is the deterministic alternative.

## Install

```bash
pip install -e .
playwright install chromium
```

## Quick check (CLI)

```bash
# One-off check
visual-verifier check http://localhost:8502 \
    --expect-text "AX02 Daily Briefing" \
    --expect-text "down vs SL26" \
    --expect-title "AX02" \
    --expect-no-console-errors \
    --screenshot ./out.png

# JSON spec file (recommended for CI / agent calls)
visual-verifier run-spec specs/examples/ax02_briefing.json --emit-status-spec
```

Exit code is `0` on pass, `1` on any failure. Easy to gate `&&` in shell pipelines.

## Spec format

Single spec or array of specs:

```json
{
  "name": "ax02-briefing",
  "url": "http://localhost:8502",
  "settle_ms": 2000,
  "expectations": [
    {"kind": "expect_status", "code": 200},
    {"kind": "expect_title", "needle": "AX02"},
    {"kind": "expect_text", "needle": "$32.55M"},
    {"kind": "expect_text", "needle": "down vs SL26"},
    {"kind": "expect_selector_count", "selector": "[data-testid='stMetric']", "count": 5, "op": ">="},
    {"kind": "expect_no_console_errors", "ignore_substrings": ["use_container_width"]}
  ]
}
```

## Built-in expectation kinds

| Kind | What it checks |
|---|---|
| `expect_status` | HTTP response code matches |
| `expect_title` | `<title>` contains a substring |
| `expect_text` | Body contains a string (case-sensitive by default) |
| `expect_selector_count` | N elements match a CSS selector (`==`, `!=`, `>=`, `<=`, `>`, `<`) |
| `expect_no_console_errors` | No JS console.error or pageerror events; supports `ignore_substrings` for known noise |

Adding a new kind:

```python
from visual_verifier.expectations import register, Expectation, Finding

@register("expect_my_thing")
@dataclass
class ExpectMyThing(Expectation):
    foo: str = ""
    def check(self, ctx: dict) -> Finding:
        return Finding(...)
```

## Library API

```python
from visual_verifier import verify_url, Spec, ExpectText, verify

# Convenience
result = verify_url("http://localhost:8502",
                    expect_text=["$32.55M", "down vs SL26"])
assert result.passed

# Full control
spec = Spec(name="x", url="...", expectations=[ExpectText(needle="x")])
result = verify(spec)
print(result.to_dict())
```

## Status-spec/v1 emission

Pass `--emit-status-spec` (CLI) or call `emit_status_spec(result)` (library) to write a `status-spec/v1` doc to `~/.operator/data/status/visual-verifier-<spec-slug>.json`. Honors `OPERATOR_STATUS_DIR` env override.

This means verifier results show up in the home machine's morning briefing alongside other tracked projects -- if a verifier check fails, portfolio_health turns red.

## Roadmap

### v0.1 (this release) -- standalone tool ✓
- Core Playwright wrapper
- 5 expectation kinds
- CLI + spec format
- Status-spec/v1 emission
- 24 tests

### v0.2 -- agentbridge mission integration
Wrap as a mission type so any agent in `agentbridge` can queue a verify run:

```bash
agentbridge submit visual_verify \
    --spec /path/to/spec.json \
    --emit-status-spec \
    --notify-on-fail discord
```

Mission result lands in agent_session events stream + status-spec doc. Other agents can call this BEFORE declaring done, blocking on the result.

### v0.3 -- MCP server
Native MCP tool calls from Claude Code:

```python
visual_verifier__check(url="http://localhost:8502", expect=[...])
visual_verifier__run_spec(path="specs/x.json")
```

Replaces the buggy `chrome-in-chrome` MCP for the verification use case.

### v0.4 -- fleet contract
Standardize a "verification expected" marker in every project's CI/agent prompts. Agents auto-call verifier before declaring done. Failed verification = status-spec yellow/red. Compounds across the fleet.

## Why not just `chrome-in-chrome` MCP?

`chrome-in-chrome` MCP is an excellent interactive tool but goes into unrecoverable "Frame ID 0 error" states after a few hours of session use. visual-verifier launches a fresh headless Chromium per verify call, so there's no session state to corrupt.

Trade-off: each call has ~3-5s of browser startup overhead. Worth it for determinism in agent loops.

## Tests

```bash
pip install -e ".[test]"
pytest tests/ -v
```

24 tests:
- 13 expectation unit tests (no Playwright needed)
- 11 integration tests (render fixture HTML, verify pass/fail)

## License

MIT

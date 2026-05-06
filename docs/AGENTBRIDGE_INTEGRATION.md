# agentbridge integration design (v0.2)

This is a design doc for wrapping `visual-verifier` as a mission type in `agentbridge`. v0.1 (this release) ships the standalone tool. v0.2 makes it callable as a fleet mission.

## Goal

Any agent in the fleet -- Claude Code on work, home Claude, scheduled recipes, codex, etc. -- should be able to **request a visual verification before declaring done**.

```python
# Before the agent posts "shipped":
mission_id = agentbridge.submit("visual_verify", spec={
    "name": "after-streamlit-fix",
    "url": "http://localhost:8502",
    "expectations": [
        {"kind": "expect_text", "needle": "down vs SL26"},
        {"kind": "expect_no_console_errors"},
    ],
})
result = agentbridge.wait(mission_id, timeout_s=60)
if not result.passed:
    raise RuntimeError(f"verify failed before declaring done: {result.findings}")
```

## Mission contract

```yaml
mission_type: visual_verify
inputs:
  spec:                # required -- inline spec or path
    name: str
    url: str
    expectations: list[Expectation]
    settle_ms: int = 1500
    nav_timeout_ms: int = 20000
    screenshot_path: str | null
  emit_status_spec: bool = true
  notify_on_fail:      # optional -- where to alert if verification fails
    - discord_channel: str
    - mission_id_caller: str  # ping the requesting agent

outputs:
  passed: bool
  findings: list[Finding]
  screenshot_path: str | null
  status_spec_path: str | null
  duration_ms: int
```

## Mission lifecycle

1. **Caller submits** mission via `agentbridge submit visual_verify --spec ...`
2. **Bridge enqueues** to a worker (could be local or any machine in the fleet)
3. **Worker spawns** `python -m visual_verifier.cli run-spec <spec> --json --emit-status-spec`
4. **Worker captures** stdout JSON + exit code
5. **Bridge emits** `agent_session` event with `mission_type=visual_verify` and the result
6. **Bridge writes** status-spec/v1 doc (already done by visual-verifier itself)
7. **Caller polls or subscribes** to mission completion

## Why not just shell out?

Today an agent CAN already do `subprocess.run(["visual-verifier", "run-spec", ...])`. Wrapping as a mission adds:

- **Cross-machine routing** -- a work-laptop agent can request verification of a public URL handled by the home machine (which has different network access)
- **Fleet visibility** -- every verify call shows up in the agent_session events stream, so morning briefing surfaces "47 verifies today, 3 failed"
- **Retry / backoff policy** -- agentbridge can retry transient failures (e.g., Streamlit not yet up) on a defined schedule
- **Audit trail** -- which agent requested which verification, with what spec, what result, when
- **Caller blocking** -- the requesting agent can wait for the mission without holding its own subprocess

## Implementation sketch

In `agentbridge/missions/visual_verify.py`:

```python
import json
import subprocess

from agentbridge.missions import register_mission, MissionResult


@register_mission("visual_verify")
def visual_verify(*, spec, emit_status_spec=True, notify_on_fail=None) -> MissionResult:
    spec_path = _materialize_spec(spec)  # write inline spec to temp file
    cmd = ["visual-verifier", "run-spec", str(spec_path), "--json"]
    if emit_status_spec:
        cmd.append("--emit-status-spec")
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    output = json.loads(proc.stdout) if proc.stdout else {}
    passed = proc.returncode == 0
    if not passed and notify_on_fail:
        _notify(notify_on_fail, output)
    return MissionResult(passed=passed, payload=output)
```

## Adoption stages

1. **Stage 1 -- opt-in**: agents that build UI explicitly call visual_verify before "done". Good fits: portfolio_health recipe (renders dashboards), morning_briefing (HTML output), AX02 Streamlit briefing changes.

2. **Stage 2 -- defaults**: agentbridge mission runner auto-injects a verify mission for any task that mentions UI/HTML/dashboard. Configurable opt-out.

3. **Stage 3 -- contract**: every operator-core recipe that produces UI output declares its verify spec inline, like:
   ```python
   class MorningBriefing(Recipe):
       verify_spec = {
           "url": "http://localhost:.../morning.html",
           "expectations": [...],
       }
   ```
   Bridge auto-runs verify after every recipe execution. Failures stop the recipe from posting to Discord.

## Observability

Each mission completion writes:
- An `agent_session` event with mission_type, caller, spec hash, result
- A status-spec/v1 doc (visual-verifier itself does this)
- A line in `agentbridge/data/missions.ndjson`

Morning briefing pulls a `verify pass rate` from the events stream:
```
Yesterday: 47 verify missions, 3 failed (94% pass rate)
  - AX02 briefing: 1 fail (CC03 dropdown missing)
  - operator-suite landing: 2 fails (mobile breakpoint)
```

## Open questions

- **Sandbox isolation**: should the worker run each verify in a containerized chromium? Probably overkill for v0.2; revisit if cross-tenancy ever matters.
- **Spec versioning**: how do we evolve expectation kinds without breaking older specs? Option: include `spec_version: "1"` in the JSON spec; reject unknown versions.
- **Headed mode for human-in-the-loop debugging**: future flag `--headed` for when an agent wants to record a video instead of a screenshot.

## Status

- [x] v0.1 standalone tool
- [ ] v0.2 agentbridge mission (this doc)
- [ ] v0.3 MCP server
- [ ] v0.4 fleet-wide contract

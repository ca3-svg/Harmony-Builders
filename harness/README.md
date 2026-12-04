# Harmony Property implementation harness

This harness drives the hybrid information-architecture redesign as a controlled loop instead of a single autonomous prompt.

The target experience is:

```text
Community → Builder → Model → Property / Quote / Listing → Evidence
```

with:

- a calm research hub;
- an adaptive desktop list/detail workspace;
- mobile drill-down navigation;
- summary-first entity pages;
- expandable evidence inspection;
- global search;
- a dedicated comparison workspace;
- URL-addressable selections.

## How the loop works

Each iteration has six bounded stages:

1. `research` — refresh the design/technical baseline and identify one narrow gap.
2. `implement` — the builder agent makes the smallest coherent change.
3. `verify` — deterministic tests, syntax checks, diff checks, and route checks run outside the model.
4. `review` — an independent reviewer scores the result against `rubric.json`.
5. `decision` — the harness chooses `KEEP`, `MODIFY`, or `REVERT`.
6. `checkpoint` — the complete trace and score are written to `.harness/runs/`.

The harness stops when the acceptance threshold is reached, a hard gate fails without a recoverable path, or the maximum iteration count is reached.

## Run it

Dry-run the plan and verify the local configuration:

```bash
python harness/run.py --dry-run
```

Run deterministic verification only:

```bash
python harness/run.py --verify-only
```

The harness always runs the bundled independent reviewer (`harness/reviewer.py`) in a separate process. It inspects repository evidence without editing files. To connect a coding agent, provide a command that reads the prompt from stdin and edits the repository in place:

```bash
export HARMONY_AGENT_COMMAND='your-agent-cli --stdin'
export HARMONY_REVIEW_COMMAND='your-reviewer-cli --stdin' # optional replacement reviewer
python harness/run.py --max-iterations 5
```

The reviewer should return JSON matching this shape:

```json
{
  "score": 84,
  "decision": "KEEP",
  "findings": ["..."],
  "next_change": "..."
}
```

If no agent command is supplied, the harness never mutates code and performs one independent baseline review. The bundled reviewer is repository-aware, but it cannot certify visual browser behavior; desktop and 390px visual QA remains an explicit follow-up gate.

## Promotion rules

`KEEP` requires:

- all hard verification commands to pass;
- no security or regression gate to fail;
- score at or above `acceptance_threshold`;
- an independent review result, unless the run is explicitly marked human-reviewed.

`MODIFY` creates the next bounded iteration with only the failed criteria in context.

`REVERT` is selected for hard regressions, security failures, score regression beyond the configured tolerance, or repeated non-progress.

The harness stores raw command output and derived scores separately so summaries never replace the original evidence.

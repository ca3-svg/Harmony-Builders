# Harmony Property harness workflow

## Skill routing

The harness does not let one agent self-certify every concern. Each stage has a bounded responsibility:

| Stage | Responsibility | Skill/tool family | Output |
|---|---|---|---|
| Baseline | Freeze the target architecture and acceptance criteria | `harness-engineering-architect`, web research | dated baseline |
| Plan | Break the next change into a reversible slice | `writing-plans`, `executing-plans` | implementation plan |
| Build | Edit the repository and add tests | `test-driven-development`, `subagent-driven-development` when work is independent | code + tests |
| Diagnose | Locate the smallest causal failure | `systematic-debugging` | diagnosis |
| Accessibility | Review keyboard, semantics, focus, contrast, zoom | `equal-standards-reviewer` | accessibility findings |
| Visual QA | Inspect desktop/mobile flows and capture evidence | browser control / desktop QA | screenshots + flow results |
| Code review | Independently review maintainability and regressions | `receiving-code-review` | review JSON |
| Promotion | Merge/deploy only after gates pass | `finishing-a-development-branch`, Railway workflow | promotion record |

The implementation agent receives only the failed criteria and the minimum repository context for the current iteration. Reviewers receive the changed files, test output, and rubric, not the builder's private reasoning.

## Target flow tests

The evaluator should exercise these flows on desktop and mobile:

1. Homepage → Builders → select builder → select model → inspect evidence.
2. Homepage → Models → select model → property/listing/quote relationship.
3. Global search for a builder, model, and address; each result lands at the correct entity.
4. Back/forward and reload preserve the selected URL-addressable entity.
5. Mobile selection collapses into a drill-down stack with a visible return path.
6. Comparison remains a separate task and does not erase browsing context.
7. Favorites can be added, voted on, commented on, ranked, and reloaded.
8. Model-level evidence is visibly distinguished from property-level evidence.

## Scoring

The score is out of 100. A hard gate failure blocks promotion regardless of score.

- 85–100: eligible for KEEP after independent review.
- 70–84: MODIFY with a bounded next change.
- Below 70: return to architecture/diagnosis; do not polish around a structural failure.

The score is not a model opinion alone. Deterministic checks cover tests, syntax, diff integrity, required route/capability markers, and security gates. The independent reviewer scores the user-facing flows and can reject a passing code build.

## Loop controls

- Maximum five iterations by default.
- One coherent change per iteration.
- No threshold changes by the implementation agent.
- No deployment from the builder stage.
- A reviewer cannot edit the code it scores.
- A failed hard gate stops promotion and records the raw output.
- Repeated non-progress produces `HUMAN_REVIEW_REQUIRED`.

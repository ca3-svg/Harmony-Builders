# Homepage design review workflow

This workflow evaluates the Munzil Homebook Overview dashboard against the action-first requirements in the dashboard design plan. It is separate from the existing information-architecture harness so a route, API, or data feature cannot compensate for a weak visual match.

## Roles

1. **Design implementer** follows [`../HOMEPAGE-DESIGN-PLAN.md`](../HOMEPAGE-DESIGN-PLAN.md), changes the Overview and its supporting read-only summary queries only, and records any scope deviation.
2. **Evidence capturer** captures exact 1280×800 and 390×844 screenshots of route `/` (Overview) from the same build. New captures use `overview-dashboard-desktop.png` and `overview-dashboard-mobile.png` so existing dashboard/model screenshots are preserved.
3. **Independent visual reviewer** compares both Overview screenshots with the dashboard plan, scores every dimension in `design-rubric.json`, checks accessibility items, and records findings in a local review manifest. The implementer cannot fill the reviewer identity or approve their own result.
4. **Design gate** verifies that evidence exists, matches the required pixel dimensions and SHA-256 values, and belongs to the current Overview/dashboard source fingerprint and commit. It calculates the weighted score and blocks acceptance when any hard check fails.

No sub-agent is required for routine edits. If an agent is used for implementation, a separate reviewer must inspect the screenshots without editing the implementation. If the environment cannot provide screenshot evidence, the gate stays at `MODIFY` until a human or independent visual-review tool completes it.

## Review loop

1. Read the design plan and record the current commit and baseline screenshots.
2. Make one coherent visual change at a time: dashboard metrics, attention and recent-update panels, responsive behavior, and accessibility states.
3. Keep model data, filters, favorites, routes, and evidence semantics unchanged unless a presentation defect requires a narrowly scoped adjustment.
4. Capture the final build at **1280×800** and **390×844**, at 100% browser zoom. Also inspect keyboard focus, 200% zoom, and reduced motion.
5. Get the reviewed commit and source fingerprint:

   ```bash
   python harness/design_gate.py --fingerprint
   ```

6. Fill `harness/design-review.template.json` into `/tmp/munzil-overview-dashboard-review.json`. Add screenshot SHA-256 values and independent scores/findings. For a file, calculate a checksum with `sha256sum .harness/design-evidence/overview-dashboard-desktop.png` (repeat for mobile).
7. Run the design gate:

   ```bash
   python harness/design_gate.py --manifest /tmp/munzil-overview-dashboard-review.json
   ```

8. Address only the failed dimensions, recapture screenshots, and repeat the independent review. A code change invalidates the source fingerprint and requires new captures.

## Acceptance rule

The design is accepted only when:

- both screenshot files are valid PNGs at the exact target dimensions and their hashes match the manifest;
- the current commit and Overview/dashboard source fingerprint match the reviewed build;
- every rubric dimension scores at least 70 and the weighted total is at least 85;
- every hard check is explicitly true;
- the reviewer is named and independent;
- there are no unresolved blockers.

The score is a gate, not a substitute for written visual evidence. Record at least one finding for each criterion group, including passing groups. Do not change weights, thresholds, or the reference during an iteration to make the result pass.

## Evidence and scope controls

- Review the dashboard requirements and hierarchy, not literal sample names or counts; the live database supplies those values.
- Do not accept a static reference image in place of a live page capture.
- Do not introduce decorative external assets or font dependencies during the design pass.
- Preserve visible focus, status conveyed through text and shape as well as color, and readable content at 200% zoom.
- Keep captures and the filled manifest in `.harness/design-evidence/` and `/tmp/munzil-overview-dashboard-review.json`; the screenshot evidence directory is ignored by git. Include a concise review result in the change record.

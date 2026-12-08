# Property detail page design and layout plan

## Goal

Bring the property detail page in line with the approved Munzil property-page mockup: clear scanning order, calm editorial styling, compact summaries, and progressive disclosure for dense research. Preserve the shared application menu, all live property data, and all existing actions and form behavior.

## Page hierarchy

1. Existing shared app navigation remains unchanged.
2. Property identity and actions: return link, address, location, favorite, review stage, edit, comments, and secondary actions.
3. Sticky property section links: Overview, Location, Details, Research, Activity, Contacts & comments.
4. Photo gallery and price/source card, followed by a compact row of the most useful known facts.
5. Desktop two-column workspace:
   - Main: overview summary with expandable full description, location with a compact interactive LotWorks map preview and an expand/collapse control, key facts with expandable secondary fields, an activity timeline with listing history, and contacts/comments.
   - Side: research coverage/evidence, household rating, and a due-diligence next step.
6. Mobile: a single column. Overview appears first, followed by research and decision, then location, facts, activity, and contacts/comments. Section links scroll horizontally when needed; property actions collapse to accessible icon controls, and the existing mobile app menu is untouched.

## Visual tokens and interaction

- Use the existing Munzil evergreen, paper, sage, and gold tokens; keep gold for focus and decision emphasis.
- Reuse the existing heading and UI font families, medium radii, restrained borders, and soft shadows.
- Keep a concise description teaser visible and put the complete source description behind a native disclosure control when it is long.
- Keep secondary facts, evidence, model matches, due diligence, costs, listing cycles, and offers available without letting them dominate the first viewport. Keep rating entry collapsed until requested and show contacts/comments side by side on desktop.
- Preserve native details/summary semantics and visible keyboard focus. Honor reduced motion.
- Do not add or derive new property data in this design task.

## Implementation sequence

1. Capture the existing detail route at 1280x800 and 390x844; record baseline UAT status.
2. Restructure the existing rendered sections into named page regions without changing their data bindings or event handlers.
3. Add the responsive grid, compact map disclosure, summary/detail disclosure, and section navigation using existing styles/tokens.
4. Update the browser harness to assert the new page regions alongside existing workflow behavior.
5. Run JavaScript syntax and focused browser UAT, inspect both screenshots against the mockup, list remaining issues, and repeat adjustments until no layout blocker remains.

## Completion criteria

- The property page follows the hierarchy above at desktop and mobile widths.
- Main and sidebar scan paths are clear on desktop; mobile content is one column with overview and decision context near the top.
- The photo, price, price per square foot, MLS/source, key facts, research status, and actions remain discoverable.
- Long descriptions and dense research are progressively disclosed.
- The compact map preview remains interactive and expands on demand without pushing the principal summary far down the page.
- Photo viewing, property comparison, source history, and adding a note are discoverable from the page.
- Section navigation works inside the full-page modal without changing browser history or closing the modal.
- Favorites, editing, comments, evidence, ratings, due diligence, model matching, costs, listing history, offers, contacts, and deletion remain wired.
- Browser UAT and responsive overflow checks pass; the final desktop/mobile captures are reviewed against the mockup.

## Review boundary

The automated browser harness verifies behavior and responsive layout. An implementer may document a visual self-review and iterate on its findings, but the independent-reviewer gate must only be passed by a reviewer who did not implement the changes. Do not alter property records to make a screenshot look better.

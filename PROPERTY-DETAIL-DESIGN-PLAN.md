# Property detail page redesign plan

## Goal

Bring a saved home/listing detail page closer to the approved Munzil mockup. Keep the shared top navigation and all current research, due-diligence, purchase, and comment actions. This page supports an active property decision, so price and source confidence must be unambiguous.

## Page hierarchy

1. Shared top navigation (unchanged).
2. Return path, property identity, and compact page actions with a property favorite and review stage beside the title.
3. Prominent listing photo/gallery with source links and a useful unavailable state.
4. Asking price, source-reported market status, MLS identity, and price per square foot when calculable.
5. A full-width at-a-glance property facts strip and saved-home duplicate check with match basis/scope.
6. A side-by-side desktop summary with a readable property description/features card and a research-status card.
7. Expandable source extraction and work areas: evidence, due diligence checklist, possible model relationships, costs, listing history, and offers.
8. Linked contacts and shared comments/files at the end of the page.

## Visual rules

Use the established evergreen, warm paper, sage, and restrained gold tokens; existing typography and inline line-icon treatment; 8px spacing rhythm; medium radii; restrained shadows. Do not add fonts, imagery, or dependencies. Never present a calculated price-per-area figure as a source fact. Keep conflicting/manual values distinguishable from the original Exa import. Show duplicate confidence in plain language and scope it to saved Munzil homes.

## Interaction and responsive behavior

- Desktop: keep global search off this detail route while leaving shared top navigation unchanged; align stage and compact actions with the title, then show photo/value summary, full-width facts, and side-by-side property/research cards.
- Mobile: single-column reading order; photo and key financial/fact summary precede secondary research; action controls wrap without horizontal scrolling.
- Edit property/address/facts in an accessible dialog; preserve source import and record correction audit history.
- Photo gallery controls are buttons with labels and visible focus; source image/listing links stay available.
- The heart control persists the household's saved-property state and includes homes on the existing Favorites page.
- Comments use the shared live comment component, include attachments/contact linking, and can be reached from the header action.
- Preserve keyboard navigation, reduced motion, 200% zoom, and visible focus.

## Implementation sequence

1. Capture requirements, current shared navigation, API payloads, and property actions.
2. Add page-scoped design rubric/gate and browser UAT coverage.
3. Add safe payload derivations for display fields, price per square foot, and duplicate status.
4. Build the summary-first visual hierarchy and responsive gallery/facts.
5. Add validated manual corrections while preserving imported source values and audit history.
6. Verify comments, linked contacts, evidence, costs, listing history, offers, deletion, and comparison actions.
7. Run automated browser UAT at desktop and 390px; inspect captures; run the full test suite, syntax checks, and harness gates.
8. Record independent review only after an independent reviewer inspects the exact captured source fingerprint. Never manufacture review evidence or call human acceptance complete based on automated tests.

## Acceptance criteria

- Shared top navigation source and runtime output are unchanged.
- Current listing data renders a large lead photo, asking price, source-reported status, MLS, key facts, and a correctly labeled price-per-square-foot calculation or an explicit unavailable reason.
- The title row stays compact, the review stage is beside it, the favorite toggles persistently, and the facts strip spans the photo/value columns.
- The lower summary shows property description/features beside research coverage and confidence counts; full extracted values remain expandable.
- Photo sources are reachable and missing/broken imagery does not imply a real photo exists.
- Duplicate checks are scoped, explain basis, and represent insufficient identifiers as incomplete.
- Manual edits persist separately from imported facts and do not rewrite original Exa data.
- The comments panel is present near page end and continues to support author/date, edit, attachment, contact links, live refresh, and search indexing.
- Existing property actions still work.
- Desktop 1280×800 and mobile 390×844 captures have no horizontal overflow; keyboard focus, reduced motion, and zoom behavior are checked.
- Automated UAT and tests pass. Visual `KEEP` requires the page-specific design gate and independent review evidence.

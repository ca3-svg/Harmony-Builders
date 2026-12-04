# Harmony homepage visual-fidelity plan

## Goal

Bring the homepage closer to the supplied Harmony Property mockup. This is a visual-design pass: retain the live catalogue and existing actions, while treating the reference as the authority for composition, hierarchy, and styling. Data names, result counts, prices, and photos may differ from the mockup because the page uses the database.

## Reference hierarchy

1. **Evergreen navigation bar** — compact brand and short descriptor at left; Explore highlighted in gold; Builders, Models, Favorites, Compare, and account navigation aligned in one row with one consistent icon style.
2. **Editorial hero** — warm paper background, calm home-and-landscape atmosphere, centered family-focused headline, concise supporting copy, and a prominent global search field.
3. **Four destination cards** — Builders, Models, Purchase quotes, and Actual addresses. Use matching outline icons, concise descriptions, aligned arrows, and a restrained sage surface.
4. **Research workspace** — three aligned columns: filters, model results, selected-model inspector. The selected home and primary facts should be understandable without opening another screen.
5. **Evidence and decision actions** — the inspector leads with a large exterior, model identity and score, then key facts, confidence-grouped evidence, and two clear actions. Detailed evidence remains expandable.

## Visual decisions

- Use the existing local serif and sans-serif stacks. Do not add external font, image, or JavaScript dependencies for decoration.
- Define homepage tokens for evergreen, paper, sage, gold, ink, muted text, spacing, radii, and shadows. Use an 8px spacing rhythm and one medium radius family consistently.
- Keep evergreen concentrated in navigation and selected/primary controls. Use gold for active navigation, focus, and decision emphasis. Keep body copy on paper or white surfaces.
- Replace text-symbol icons with a consistent inline SVG icon set or existing local assets. Preserve accessible names for icon-only controls.
- Use a locally available, appropriately licensed exterior/landscape image for the hero atmosphere if one exists. Keep essential text on the paper surface, not over complex artwork. If no suitable local image exists, keep the background treatment quiet and CSS-only.
- Use soft shadows only to separate the workspace cards from the paper surface. Avoid adding decoration that competes with the home imagery or evidence.

## Layout targets

At **1280 × 800**:

- Keep the navigation to one compact row.
- Center the hero content and search; show the four destination cards as one row.
- Give the three-column workspace enough room to read: approximately 300px for filters, 490px for results, and 450px for the inspector, with flexible adjustment for the real viewport.
- Keep the model list independently scrollable only when its content exceeds the viewport; do not clip the selected home or filter controls.
- Model cards should consistently align an exterior thumbnail, name and builder, compact facts, favorite affordance, and priority score.
- The inspector should align the exterior image, score, concise facts, confidence groups, and actions as in the reference.

At **390 × 844**:

- Preserve a readable hero and usable search field without horizontal scrolling.
- Let destination cards wrap to two columns.
- Collapse the workspace to drill-down: filters/results first, then selected-model detail with a clear back action. Keep the selected model and its actions easy to find.
- Keep keyboard focus, controls, and text usable at 200% zoom; do not rely on color alone for saved or evidence status.

## Implementation sequence

1. Capture the current homepage at the two target viewports and record the current commit as the visual baseline.
2. Consolidate homepage tokens and remove conflicting one-off styling before tuning individual components.
3. Rebuild the navigation and hero composition to match the reference hierarchy.
4. Refine destination cards and the three-column workspace proportions.
5. Refine model cards and the selected-model inspector, including favorite affordance and confidence-grouped evidence presentation.
6. Rework responsive transitions and visual states: selected, saved, empty, unknown, loading, and unavailable.
7. Capture screenshots at both target sizes, run the design gate, and request an independent visual review against the mockup. Repeat only on specifically failed criteria.

## Completion criteria

- The live database still supplies model, builder, address, quote, score, evidence, and favorite state.
- At desktop, the page follows the mockup’s navigation → hero/search → destination cards → three-column workspace hierarchy.
- At mobile, the hierarchy remains clear and usable without horizontal overflow.
- Homepage styles use the declared design tokens; icons, radii, spacing, and evidence status styling are consistent.
- Independent review scores at least 85/100, no dimension scores below 70, all hard checks pass, and screenshot evidence is tied to the reviewed commit.
- Functional or data changes outside what is necessary for the visual presentation are excluded from this design pass.

## Deliberate exclusions

This plan does not change the app’s information architecture, filtering rules, sorting rules, data model, evidence semantics, authentication, or deployment setup. It does not require sample data to match the mockup.

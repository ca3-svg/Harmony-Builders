# Munzil Homebook overview dashboard plan

## Goal

Make the Overview route a calm, useful dashboard for the Munzil household. It should answer three questions at a glance: which path should I take, what needs attention, and what changed recently? Keep the live database and all existing routes and actions. The dashboard must not imply that a discovered listing link is a verified active listing, or combine model and resale ratings into one score.

## Overview hierarchy

1. **Munzil Homebook navigation** — compact evergreen brand lockup, short family tagline, predictable route navigation, visible focus.
2. **Editorial welcome and global search** — warm paper surface, household-specific headline, concise explanation, prominent search.
3. **Two primary paths** — Build a new home and Review homes for sale remain the main actions.
4. **Research snapshot** — four clickable counts based on live records: saved models, homes under review, unreviewed listing links, and active build projects. A failed source must read Unavailable rather than zero.
5. **Needs attention** — only current actionable items: candidate links requiring source review, homes still in Inbox, and unread property updates. Candidate links are explicitly identified as unverified search leads. Show the most recent discovery check when available.
6. **Recent updates** — up to four recently edited model preferences, home reviews, or build projects, with the actual update date. Do not label this as recently viewed.
7. **Secondary destinations** — builders, home models, and Munzil favorites remain available without competing with the two main paths.

## Data contract

- Saved models are distinct model IDs with a saved favorite preference.
- Homes under review exclude terminal purchased, declined, and archived stages.
- Active build projects exclude complete, paused, and declined stages.
- Unreviewed listing links come from the candidate endpoint. Counts are leads, not verified listings or confirmed new-listing events.
- Recent updates use each source record's `updated_at` timestamp. The dashboard does not invent a last-viewed history.
- If one endpoint fails, preserve the other dashboard values and label that source unavailable. Do not convert partial failures into zero counts.
- Model scores and resale property ratings remain separate.

## Responsive behavior

At **1280 × 800**, keep the navigation compact; center the hero and search; place the two primary paths together; use four clear summary cards; and align Needs attention and Recent updates in two readable panels.

At **390 × 844**, avoid horizontal scrolling. Keep search usable, stack the two paths, arrange summary cards in a readable two-column grid, and stack the attention and recent-update panels. Preserve keyboard focus and readable status labels.

The detailed model explorer remains on `/models` with its existing adaptive desktop workspace and mobile drill-down behavior. This dashboard change does not replace or duplicate that workflow.

## Visual and accessibility rules

- Use the existing local serif/sans-serif stacks, evergreen, paper, sage, gold, spacing, radius, and shadow tokens.
- Keep one clear primary action per panel. Make the full summary card clickable with a visible keyboard focus state.
- Convey attention status through text and shape as well as color. Use explicit loading, unavailable, and empty states.
- Keep text on solid paper/card surfaces, meet WCAG 2.2 AA contrast, support keyboard navigation and 200% zoom, and respect reduced-motion preferences.
- Do not add dependencies or remote decorative assets.

## Completion criteria

- Counts and recent updates are populated from the live app APIs and catalogue preferences.
- Every count links to its relevant workflow; attention items link to the action needed.
- Candidate links are clearly distinguished from verified active listings, including their last-check time when available.
- API failures are explicit and never displayed as a misleading zero.
- Build and resale stages/ratings remain independent.
- Desktop and 390px captures are reviewed against this plan; no horizontal overflow, missing focus, or unreadable content remains.
- The independent visual design gate scores at least 85/100, no dimension below 70, and every hard check passes.

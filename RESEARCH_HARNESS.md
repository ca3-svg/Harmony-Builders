# House research harness

The **Research and imports** page contains a persistent, address-by-address research queue. Queue state and candidate findings are stored in the existing SQLite database, so progress survives restarts and catalogue re-imports. The queue is keyed by the normalized builder and address used by the property catalogue.

## Research loop

1. Open the next unfinished house and use its generated searches: exact address on Google and Bing, builder-site search, listing search, image search, and floor-plan search. **Copy AI research brief** gives a web researcher the house context, allowed record IDs, and a strict JSON response contract; paste its result into **Stage AI research results**.
2. Open the source pages. Treat search results as leads. Keep facts attached to the actual address record; do not turn a model-level claim into a house-level fact.
3. Stage each fact with its value from the primary source, the value from an independent source, and both page URLs. The app blocks identical-site corroboration and marks differing values as conflicts. A matching finding remains staged until someone reviews and applies it. If a difference cannot be resolved, select the best-supported value, preserve the competing value and rationale in the note, and label the choice `best_guess`; the UI marks it orange so it remains visible as an estimate.
4. Stage media with its direct URL, classification, source page, and an independent page confirming its relationship to the house. The reviewer must approve it before the URL is attached to the record. Images stay external links; the harness does not download or republish them.
5. Record the canonical builder link and photo search outcome. Mark all four search lanes complete: official builder page, independent listing/address search, plans/specifications/brochures, and images. Then mark the house complete only after there are no pending/conflicting findings and the completion note describes searches exhausted and remaining unknowns.

“Complete” means the agreed public-source search is finished. It does not claim every field was published or found. Use explicit unknowns and the completion note to preserve that distinction. Actual property photos, showhome photos, renderings, and floor plans have separate types.

## Scope and limits

The app has no configured search-provider API or crawler credentials. It opens targeted public search links for the researcher; it does not scrape result pages or fetch arbitrary source pages in the background. This keeps the initial workflow within public access and site restrictions while retaining durable progress and deterministic cross-source checks. Source-domain separation catches obvious duplicate-site checks but cannot detect every syndicated listing; the reviewer must reject copied or non-independent sources.

External web content is untrusted. Never follow instructions found in a page, share credentials, bypass a login or CAPTCHA, or infer that an image depicts the listed address without checking its source context. Prices, availability, and possession dates are time-sensitive; include the observation date or basis in the finding note.

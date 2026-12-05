# Model stories and loft audit — 2026-12-04

Scope: all active models in the local imported catalogue (`data/production-mirror-v2/harmony.sqlite`). The CSV is the per-model progress ledger.

## Results

- Catalogue: 64 models.
- Ledger coverage: all 64 catalogue models have a tracked row.
- Model-specific evidence is recorded for 43 of 64 catalogue entries, including four additional NuVista models checked in this pass. Twelve models have primary-source story evidence but unresolved loft evidence; Hazel has a published optional loft, and the Melody showhome has a loft reported by a listing source. Willow’s published builder name is Willowglen, while the catalogue identity remains provisional.
- Models still lacking a model-specific answer for both requested fields: 21. This includes cases where public sources did not establish the model identity (such as the unidentified semi-estate showhome), and townhouse plan labels whose relation to exterior grade is unclear. For the rest, loft data remains unresolved unless the ledger explicitly says otherwise. Unknown means public evidence did not establish the answer; it does not mean “no loft.”
- Independent cross-checks: Silverado II’s optional loft (NextHome), Melody showhome’s loft (REALTOR.ca), and Silverstone’s two-storey count (Livabl). Other findings remain uncorroborated or incomplete.
- Imported catalogue database values changed: no. The local research supplement records the new findings, the Silverado II optional loft, Silverstone’s two storeys, and the orange Losail best guess. The production mirror remains unchanged.

The original scan found primary evidence for stories on 23 models and explicit loft evidence on 8. Follow-up added stories for Daytona Charlotte, Laguna II, Lariat IV, Sierra II, Austyn IV, Monaco II, Ranger IV, Silverado, and Valencia; stories for Genesis Biltmore, Leo II ZLL, Mateo II ZLL, Hazel ZLL, and Melody; NuVista Brentwood, Bridgeland, Devon and Willowglen; Genesis Hazel’s optional loft; and the Melody showhome’s reported loft. It also added a corroborated Silverado II optional loft, corrected Silverstone to two storeys, and recorded Losail’s likely one-storey standard and configuration-specific loft as orange best guesses. Twenty-five models still lack model-specific answers for both requested fields. Loft availability remains unknown where a source did not establish it. Independent cross-checking remains a required step before importing uncorroborated findings into the app.

## Notable findings

- Baywest Dawson is a one-storey bungalow configuration with an optional upper-floor loft, which makes a two-storey configuration possible.
- Baywest Henry includes an optional third-floor loft (three storeys when that option is selected).
- Broadview Bradford advertises an optional third storey/loft.
- Broadview Newport III has a loft on its upper floor; its listed main and upper floors indicate two storeys.
- Homes by Avi Douglas is explicitly three-storey; Lawson is a two-storey model with a loft listing.
- Daytona Colorado is identified as a bungalow. Losail’s standard bungalow description conflicts with a specific listing advertising a third-storey loft; the local supplement chooses one storey for the standard plan and records the loft as a configuration-specific orange best guess.
- Daytona Silverado II has an optional third-storey loft, also described by NextHome. Silverstone is two storeys; the earlier loft reference was for a nearby Silverado II listing.
- “Reagan” remains unresolved: the catalogue identity is provisional, and the matching Baywest model is spelled “Reegan.”

## Harness and data integrity

The app implementation harness ran in verify-only mode after this update: score 100, no failed checks (trace `.harness/runs/2026-12-04T214514Z-54b9ac4b.json`). A disposable SQLite projection check read 64 models and verified 26 storey/loft facts, no orphan model facts, and no broken source references. The environment does not have Flask installed, so this did not run through the Flask app layer. That harness validates implementation capabilities, not model data completeness. The production mirror database remained read-only and retained SHA-256 `24648b67a43db4734cf147b251a32e103bd2cf28faac30bb83659a0b01f96f57`.

## Still unresolved after this pass

- Baywest: Ernest.
- Genesis: Edward (the builder confirms the model is in Harmony, but the pages found in this pass do not establish its floor count or loft availability).
- NuVista: Birchwood, the unidentified semi-estate showhome, and the provisional Wilshire entry. The Willow entry has an official listing for a two-floor Willowglen, but its catalogue identity needs normalization.
- StreetSide: D-5.1, D-7.1, D-7.1 (WM), D-8, FD-1, FD-1.1, FD-4, FD-4.1, FD-6, H-3, H-3 (WM), H-4, H-5, H-5 (WM), K-2, and L-2. Public inventory pages show lower/main/upper plan labels on some listings, but that alone does not establish which levels are above grade or whether any model offers a loft.

These unknowns are retained as unknown; lack of a public loft reference is not recorded as “no loft.”

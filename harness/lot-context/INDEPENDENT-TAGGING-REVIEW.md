# Independent review of automatic outdoor tagging

Reviewed 12 December 2026 by a separate Codex reviewer. Scope was source suitability and classification design. No external survey or municipal endorsement was obtained.

## Findings

The previous readiness gate incorrectly requires both greenspace and terrain attributes inside the parcel file for any automated enrichment. Each claim should use the evidence relevant to that claim. Even a high interface test score cannot validate geographic accuracy.

The local HouseSigma archive contains 156 listing records. A preliminary phrase search found relevant wording in rawSource.visiblePageText. Listing text needs filtering because it combines descriptions, AI summaries, marketing and unrelated page content. An exact parcel match, a property-specific sentence, a source link and an observation date are required before attaching a reported claim. A sold listing can support a historical observation. Its wording alone cannot establish conditions today.

| Example | Supported result | Limit |
|---|---|---|
| 142 Brome Bend | Source reports mountain views from the loft. | Compass orientation requires independent evidence. |
| 90 Juneberry Heights | Page reports farmland and pathways behind the property. | Check original description and observation date before describing a current field edge. |
| 103 Brome Bend | Listing reports backing onto green space. | Permanent designation requires an approved plan. |
| 3 Prairie Smoke Rise | Listing reports open fields and mountain views. | A dated observation may become stale as development proceeds. |
| 10 Harbour Way | Exclude “mountain views while paddling” from the lot's view tags. | Experience on the lake does not locate a sightline within the house. |

LotWorks has 92 parcels with product type Lake Estate. Neither the product name nor the Edgewater zoning label establishes a lake view.

## Map and release checks

- Use adopted land-use or registered reserve geometry for planned greenspace. A shared segment can support adjacency. A corner touch or public road between parcels needs a different classification.
- Georeference a plan image against multiple spatially distributed, stable landmarks. Record the map edition and compare alignment against landmarks withheld from calibration. Suppress ambiguous boundary claims when alignment error approaches the measured separation.
- Lake polygons support shoreline distances. Floor-specific visibility additionally needs directional evidence, building height, obstructions or explicit listing or site observations.
- Record the current mapped development boundary separately from the final adopted boundary. Exclude adjoining construction phases and temporarily vacant residential parcels from field-edge claims.
- Report coverage and false positives for each tag separately. Include exact-address positives, nearby-address negatives, general community marketing, a mixed pair of relistings and an unlinked property in acceptance tests. Review uncertain auto-tags separately and preserve household edits.

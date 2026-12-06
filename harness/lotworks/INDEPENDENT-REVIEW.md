# Independent LotWorks harness review · 2026-12-06

**Decision: changes required before interactive map acceptance.** The review covered the local source, plan L6–L8, saved run 4, and both saved inventories. A second reviewer independently inspected the implementation. The audit replayed the isolated change scenarios and exercised malformed input locally. It did not refresh the upstream map.

| Priority | Finding | Evidence required for closure |
| --- | --- | --- |
| Blocking | The app sends users to the external map. Converge runs data collectors. It can accept a run without opening the app. | Exercise the actual authenticated lots directory and contextual property routes at desktop and 390px. Assert pointer and keyboard pan, zoom, reset, selection, filters, legend, exact/ambiguous/missing address behavior and property navigation. Require these results in the product gate. |
| High | The full export includes 104 IDs absent from the snapshot used for change detection. | Use successive complete community snapshots for history. Verify an event on a lot outside the original viewport and preserve prior history across the migration. |
| High | A synthetic one-record export with a one-vertex polygon passed every full-detail check. The response length and its own total can agree after a large coverage loss. | Check ring closure, distinct vertices, sensible coordinates and community bounds. Reconcile the roster against the previous good capture and distinguish genuine inventory changes. |
| High | Full-detail capture overwrites the latest export before checking the accumulated errors. | Stage and validate a new artifact before atomic replacement. Demonstrate the previous good capture survives an invalid or interrupted run. |
| High | The review fingerprint excludes the full-detail collector, plan and application implementation. | Bind acceptance to those files, UAT code and the reviewed data artifact. Invalidate acceptance when any relevant input changes. |
| Medium | Capture retries do not implement enhancements. A free-text retest can close feedback after a generally passing run. | Attach a reproducible failed case to each blocker and require its specific passing regression result before closure. |

Run 4 contained 1,572 unique addresses. All 1,468 viewport IDs existed in the full inventory and their statuses agreed. Seven isolated tracker checks passed on replay. The source contains no observed prices, so price-change evidence comes from fixtures. These results establish inventory capability for that snapshot. Interactive product acceptance remains open.

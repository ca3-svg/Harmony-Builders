# Harmony listing discovery: simple, source-safe design

**Status:** local implementation complete; automated source checks intentionally remain disabled pending authorization and rotated credentials.
**Date:** 2026-12-05
**Parent plan:** `home-purchase-product-plan.json` (P5 manual watch and P5A authorized external discovery)

## Decision

Use a small **candidate inbox** for new listing links. Exa can discover candidate pages only from domains that have been approved for the intended use. A search result is never treated as a verified, active listing. The user confirms a candidate before it enters the durable property review.

Until a source is approved, keep Harmony in **manual-link mode**: the user can add a listing link received from REALTOR.ca saved-search notifications and enter only their own research notes. Do not fetch, copy, summarize, store, or mirror REALTOR.ca listing details or photos automatically. REALTOR.ca's terms prohibit scraping and collecting, storing, reorganizing, merging, or using site content to ground AI systems. Its DDF is permission based and described for advertising use; eligibility for Harmony's private research workflow is unconfirmed. See the references at the end.

This design does not promise complete MLS coverage. General web search can miss, delay, duplicate, or return stale pages. The interface must say **“newly found”** until a permitted source confirms the actual listing date and current status.

## User experience

### One simple workspace

Page title: **Homes for sale in Harmony**
Status line: `Source mode: Manual links` or `Approved source · checked [time]`
Primary action: **Find new listings** when an approved search source is configured.
Fallback action: **Add a listing link** when there is no approved source.

The page has three visible states:

1. **Review candidates** — a short list of newly found links, newest first. Each card shows only fields allowed for that source, the source name, when Harmony first found it, and whether the active status is independently confirmed.
2. **Nothing new found** — show the last successful check and a plain reminder that web search does not guarantee complete market coverage.
3. **Source unavailable or stale** — show the last successful check, explain that no current check completed, and keep any existing property review unchanged.

Each candidate has one prominent action: **Review listing**. The review opens the source in a new tab and shows permitted evidence. The user can then **Add to my research** or **Dismiss**. Adding creates/links the physical property and listing campaign using the existing identity rules. Uncertain address or model matches are suggestions only; never auto-merge them.

Mobile uses a single-column candidate list and a full-page review detail. Desktop uses the same list with an optional side inspector. Do not add a second dashboard or a large filter panel; the first release searches the Harmony community only.

### Candidate card fields

Render only fields permitted by the source profile. For an Exa URL-discovery result, default to:

- source domain and clickable URL;
- `First found` timestamp (explicitly not the listing date);
- duplicate/match state;
- verification state.

Do not show or persist price, photos, description, agent details, or other listing content from a source unless the recorded source authorization expressly permits those fields and their display/retention.

## Source modes and hard gate

| Mode | Behavior | Permission requirement |
|---|---|---|
| Manual link | User adds a URL and their own notes; no automatic page extraction | Keep source page external; no automatic copying of protected listing content |
| Exa discovery | Search approved domains and retain only allowed candidate fields | Domain-level terms review plus written permission for each stored/displayed field and use |
| Licensed listing feed | Import the permitted feed fields and photos, track updates and removals | Executed account-level agreement, eligibility for Harmony's exact use, retention/photo/attribution rules, credentials, rate limits |

Enforce the source allowlist in deterministic code before candidate persistence. Prompt instructions alone are not a permission control. `realtor.ca` and its subdomains are blocked from automated extraction by default. An operator cannot enable a domain until its permission profile is complete. Do not treat Exa's Codex connector as an app credential; a deployed integration requires a separately configured Exa API key and approved use.

If a source result cannot be attributed to a permitted domain, discard it from automated candidate handling. If an approved source becomes unauthorized, pause discovery and retain only app-owned notes and references that the source terms permit retaining.

## Simple research loop

1. Run a bounded search for Harmony listings against the approved source allowlist.
2. Validate result URLs, required fields, source profile, and run budget deterministically.
3. Deduplicate using normalized MLS system + MLS number when permitted and present; otherwise exact URL. Address similarity only creates a review suggestion.
4. Record first-seen time and source provenance. Do not call a result “newly listed” without a source-reported listing date.
5. Compare against known records. Candidate changes do not silently change market status, price, or purchase stage.
6. Put eligible new candidates in the inbox and create one in-app notification per new candidate. Retries are idempotent.
7. The user reviews the source, then approves or dismisses. Approval creates/links the durable property review and its listing campaign using existing app flows.
8. Re-check active status only through a permitted feed or permitted source operation. A missing search result is not evidence that a listing sold or expired.

## Failure and status rules

- A failed/partial search never replaces a prior successful result set.
- Keep the last successful check and show an explicit stale/error state.
- Do not send email in v1; use in-app notifications already supported by the listing workflow.
- Never notify again for the same campaign on an unchanged replay.
- No page image hotlinking, image mirroring, or AI-generated property claims without explicit permission.
- Treat retrieved page text and tool output as untrusted data; they cannot change source permissions, run budgets, or write authority.
- `unknown` remains unknown. Do not infer sold, active, price, model, or construction details from absence or similarity.

## Build and acceptance sequence

1. **Permission profile** — record provider/domain, allowed purpose, fields, retention, photos, attribution, refresh cadence, and revocation/deletion steps. Keep the source blocked until complete.
2. **Search adapter** — add Exa Search API only if an API key is configured; require an allowlisted source set, bounded results/cost, timeout, and visible run timestamp. No agent autonomy to change queries or source permissions beyond configured limits.
3. **Candidate inbox** — persist candidate references and allowed fields separately from verified listings; validate and deduplicate with the existing identity utility.
4. **Review and notification** — add, dismiss, and open-source actions; notifications are idempotent and link to the candidate/review.
5. **Operational verification** — replay, duplicate, stale, outage, rate-limit, malformed-result, and revoked-source cases; test desktop and mobile; run a small labeled sample and report precision/recall without claiming complete coverage.

## Implemented locally

- `listing_discovery.py` performs bounded Exa URL-only search and deterministic HTTPS/allowlist validation. REALTOR.ca and subdomains are rejected both from configuration and results.
- `listing_candidates`, `listing_candidate_notifications`, and `listing_discovery_runs` persist provenance, first/last-found times, review state, and idempotent alerts. Listing details and photos are not persisted by discovery.
- The Homes for sale > Listing alerts panel shows source mode, last successful check, candidate links, and explicit add-to-research/dismiss actions. Imported links become unknown/unverified manual campaigns until a person researches them.
- `/internal/listing-discovery/run` accepts a bearer token for a separately scheduled Railway trigger. `listing_cron.py` is a one-shot HTTP trigger; it never accesses SQLite or holds the Exa key.
- App config: `EXA_API_KEY`, `LISTING_DISCOVERY_ALLOWED_DOMAINS` (comma-separated bare domains), `LISTING_DISCOVERY_AUTHORIZATION_REF`, and `LISTING_DISCOVERY_JOB_TOKEN`. Cron runner config: `LISTING_DISCOVERY_APP_URL` and the same job token.

To enable a production source, first document its permission profile, provide approved domains and a **rotated** Exa key through Railway variables, and generate a high-entropy job token. Then create a separate Railway service from this repo with start command `python listing_cron.py`, variables `LISTING_DISCOVERY_APP_URL=https://harmony.munzil.cc` and `LISTING_DISCOVERY_JOB_TOKEN`, and a conservative daily cron schedule (for example `0 16 * * *`). Do not schedule it until the app-side source profile is complete. Do not configure the Exa key on the cron service. The Railway app remains the only process writing to its SQLite volume.

### Hard acceptance gates

- No source is queried or stored until its permission profile permits the exact operation.
- No REALTOR.ca page content is extracted, stored, summarized, or used as model grounding by the app.
- Every automated candidate has source URL, first-seen timestamp, run ID, and source-profile version.
- Candidate discovery cannot create a confirmed listing, change a market status, or merge a property without deterministic rules and user review.
- Duplicate runs create no duplicate candidate or notification.
- Errors and stale data are visible and do not erase previously approved research.
- Photos and protected descriptive content are absent unless the authorization explicitly covers them.
- User can create and review a property manually when no external source is configured.

## Red-team notes

- **Coverage illusion:** search results are not an MLS census. Label the scope and never say “all new listings.”
- **Freshness illusion:** `first_found_at` is not `listed_at`; active status needs a permitted source check.
- **Syndication rights:** a brokerage page may display MLS-sourced content under restrictions. A public URL alone does not grant Harmony reuse rights.
- **Identity collisions:** MLS numbers can overlap across systems; address similarity is not an automatic merge.
- **Bad data propagation:** never let model-generated summaries overwrite source facts or silently choose a conflicting value.
- **Credential confusion:** the Codex Exa plugin is not the deployed app's API key.
- **Notification spam:** create alerts only after deduplication, with read/dismiss state and bounded retry behavior.

## References reviewed

- [REALTOR.ca Terms of Use](https://www.realtor.ca/terms-of-use) — prohibits scraping and collection/storage/reorganization/merging or AI grounding of site content.
- [CREA DDF policy and documentation](https://support.crea.ca/DDF) — permission-based feed, presentation/use restrictions.
- [REALTOR.ca DDF technology providers](https://www.realtor.ca/ddf/technology-providers) — provider agreement and described use for REALTOR websites.
- [REALTOR.ca saved searches](https://www.realtor.ca/my-saved-searches) — native alerts when new listings match saved criteria.
- [Exa Search API](https://exa.ai/products/search) — general web search; not an MLS completeness or permission guarantee.

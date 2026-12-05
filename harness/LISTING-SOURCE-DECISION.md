# Listing data source and identity decision

Decision date: 2026-12-05
Scope: local product design and implementation; no production feed is enabled.

## Source authorization

**Decision: manual-only source entry for the initial release.** The presence of
public DDF API documentation does not establish this account's eligibility,
permitted display/retention fields, photo rights, or permission to poll. No
scraper, DDF client, scheduled feed job, or redistribution of listing images is
to be enabled until an authorized agreement and account-level eligibility have
been confirmed and recorded. Consumer-facing REALTOR.ca and CREB pages may be
opened by the user as external links; the app must not scrape them.

The interface may store a user-entered MLS system, MLS number, public listing
URL, observed time, price/status as manually reported, and user-owned notes.
Photos may be uploaded by the user or linked only when the user has permission;
do not mirror or re-host third-party listing photos by default. The manual
workflow remains usable without an MLS number or photo.

Before any future feed integration, record the account eligibility decision,
contract/license, allowed fields, cache/retention window, image treatment,
attribution/link requirements, rate limits, and deletion process. If any of
these remain unclear, keep manual-only mode.

## Identity rules

- **Property** is the physical home, represented by an app-owned stable ID.
  Address and parcel are match evidence, not the primary key.
- **Listing campaign** is one marketing period for a property. Its identity is
  `(MLS system, normalized MLS number)` when both are known. Do not assume MLS
  numbers are globally unique across boards/systems.
- **Source copy/observation** is a dated record of what a source showed. Keep
  source URL, observation time, and prior values so changes and outages do not
  erase history.
- Retain the original MLS string and derive a comparison key by uppercasing and
  removing whitespace and punctuation. Never strip leading zeroes.
- Same system + same comparison key is a campaign duplicate candidate. Exact
  normalized URL can identify a replay from one source. Same address with a new
  MLS number is only a possible relisting; require an explicit user decision to
  attach both campaigns to one property.
- Similar or incomplete addresses never trigger automatic merges. An uncertain
  model/builder link is explicitly marked as suggested and can be rejected.

## Fixture and review

`fixtures/listing-identity-cases.json` is synthetic, contains no live listing
data, and covers replay, separate MLS systems, relisting, and uncertain address
matches. `test_listing_identity.py` exercises the normalization and match
classification rules.

## References reviewed

- https://ddfapi-docs.realtor.ca/ — documentation exists; actual eligibility and
  legal display/retention permissions remain unverified.
- https://www.realtor.ca/mls/ — consumer lookup entry point, not an ingestion
  permission.
- https://www.creb.com/Consumer_Hub/Listings/ — local consumer context, not an
  ingestion permission.

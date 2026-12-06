# Listing data source and identity decision

Decision date: 2026-12-06
Scope: Exa public-web search and user-selected page imports; no licensed MLS feed is enabled.

## Exa page imports

Exa is used as the page retrieval and extraction service. Discovery searches the public web, and when a family member adds a candidate or listing URL the app calls Exa Contents to extract structured listing fields and page image URLs. This path has no application domain allowlist and does not block REALTOR.ca. The app does not fetch pages directly, bypass login/access controls, or mirror image files; image URLs remain linked to their source.

Exa results fill blank canonical fields. Existing family-entered values are retained and disagreements remain visible on the property review. The original listing URL and retrieval timestamp are kept with the result, and the source page remains linked for review. Missing values remain missing.

A licensed MLS/DDF feed is a separate integration. Its account eligibility, contract, field rights, photo treatment, polling, and retention rules still need to be established before that feed is enabled; those feed requirements do not gate Exa search or Contents page imports.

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

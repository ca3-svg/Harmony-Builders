# Harmony listing search and Exa import

**Purpose:** find Harmony resale listing pages, let the family add a page to its research, and use Exa to read the page and prefill the property record.

## User flow

1. **Find new listings** runs a bounded Exa web search for Harmony, Calgary, and Springbank listing pages. It searches the public web without an application domain allowlist.
2. Search results enter the **Newly found links** inbox as links to review. A result is a lead; it is not labeled as an active listing until the source page says so.
3. **Add and retrieve details** saves the link to a property review and calls the Exa Contents API on that exact page.
4. Exa returns structured fields and image links. The app fills blank address and listing fields, preserves values already entered by the family, and records any disagreement for review.
5. The property page shows the listing facts, description, and horizontally scrollable photos with the original page linked beside them. **Refresh details with Exa** reruns the extraction when the page changes.

The same page extraction runs when a user adds a listing URL directly or adds another listing campaign to a property. If Exa is temporarily unavailable, the property and URL remain saved, the page shows the failure, and the family can retry.

## Data extracted from a public listing page

- Street address, unit, city, province/state, postal code, country, and parcel identifier
- MLS system and number, asking price and currency, reported status, and listing date
- Property type, bedrooms, bathrooms, floor area, lot area, stories, garage, year built, annual property tax, and monthly condo fee
- A concise source description and listed features
- Up to 12 image links and available image alt text

Exa is instructed to return null when a page does not state a field. The app does not invent missing values. Existing family-entered values stay in their canonical fields; if Exa reports a different value, both values are shown in a reviewable conflict. Extracted structured details and the retrieval timestamp remain attached to the listing campaign.

## Exa integration

- `EXA_API_KEY` is used by the app server for both `/search` and `/contents`.
- `/search` returns candidate links; `/contents` reads the link selected by the user and returns JSON-schema summary data plus rich image links.
- The known-page importer has no source-domain allowlist and does not block REALTOR.ca. It validates that the URL is a public HTTPS address, then delegates page fetching and extraction to Exa.
- Automated discovery searches the full web. Its query, result count, timeout, and saved fields remain bounded; only public HTTPS result links are accepted into the candidate queue.
- Exa page content is untrusted input. It only populates the documented property fields; it cannot change app access, query scope, or write authority.
- API keys stay on the server and are never returned in API responses or written to listing snapshots.

## Verification

Cover successful extraction, empty fields, public photos, malformed Exa output, unavailable pages, missing credentials, provider rate limits, URL safety, conflicting saved values, duplicate MLS identities, and retry after a failure. Use mocked Exa responses for repeatable tests; never write UAT records into production data.

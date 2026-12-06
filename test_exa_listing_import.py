"""Tests for Exa-backed extraction of known property listing pages."""
import json
import unittest
import exa_listing_import


class ExaListingImportTests(unittest.TestCase):
    def test_public_https_url_is_not_domain_gated(self):
        url="https://www.realtor.ca/real-estate/1234"
        self.assertEqual(exa_listing_import.validate_page_url(url),url)
        for value in ("http://example.com/listing","https://127.0.0.1/private","https://localhost/listing","https://user@example.com/listing"):
            with self.subTest(value=value),self.assertRaises(exa_listing_import.ExaImportError):
                exa_listing_import.validate_page_url(value)

    def test_exa_contents_extracts_structured_facts_and_image_links(self):
        page_fields={
            "address_line":"123 Example Rise","city":"Calgary","region":"AB","postal_code":"T3Z 0A1",
            "mls_system":"CREB","mls_number":"A1234567","asking_price":725000,"currency":"CAD",
            "market_status":"listed","property_type":"Detached","bedrooms":4,"bathrooms":3,
            "floor_area_sqft":2480,"lot_area_sqft":5200,"stories":2,"year_built":2022,
            "description":"A four-bedroom family home in Harmony.","features":["Open kitchen","Mountain views"],
        }
        payload={"results":[{"title":"123 Example Rise | Listing","url":"https://www.realtor.ca/real-estate/1234","summary":json.dumps(page_fields),"extras":{"richImageLinks":[{"url":"https://images.example.net/home/front.jpg","alt":"Front exterior"},{"url":"http://images.example.net/unsafe.jpg","alt":"Unsafe"}]}}],"statuses":[{"id":"https://www.realtor.ca/real-estate/1234","status":"success","source":"crawled"}]}
        class Response:
            def __enter__(self):return self
            def __exit__(self,*args):return False
            def read(self,_size):return json.dumps(payload).encode()
        captured={}
        def opener(request,timeout):
            captured["url"]=request.full_url
            captured["header"]=request.get_header("X-api-key")
            captured["payload"]=json.loads(request.data)
            captured["timeout"]=timeout
            return Response()
        result=exa_listing_import.fetch_listing("server-key",page_fields_url:="https://www.realtor.ca/real-estate/1234",opener=opener)
        self.assertEqual(captured["url"],exa_listing_import.EXA_CONTENTS_URL)
        self.assertEqual(captured["header"],"server-key")
        self.assertEqual(captured["payload"]["urls"],[page_fields_url])
        self.assertEqual(captured["payload"]["maxAgeHours"],0)
        self.assertNotIn("includeDomains",captured["payload"])
        self.assertEqual(captured["timeout"],40)
        self.assertEqual(result["fields"]["address_line"],"123 Example Rise")
        self.assertEqual(result["fields"]["asking_price"],725000)
        self.assertEqual(result["fields"]["market_status"],"listed")
        self.assertEqual(result["photos"],[{"url":"https://images.example.net/home/front.jpg","alt":"Front exterior"}])

    def test_missing_key_and_page_failure_return_safe_messages(self):
        with self.assertRaisesRegex(exa_listing_import.ExaImportError,"not configured"):
            exa_listing_import.fetch_listing("","https://example.com/listing")
        import urllib.error
        def opener(_request,timeout):
            raise urllib.error.HTTPError("https://api.exa.ai/contents",429,"secret provider detail",{},None)
        with self.assertRaisesRegex(exa_listing_import.ExaImportError,"rate-limited") as exc:
            exa_listing_import.fetch_listing("secret-key","https://example.com/listing",opener=opener)
        self.assertNotIn("secret-key",str(exc.exception))
        self.assertNotIn("secret provider detail",str(exc.exception))


if __name__=="__main__":
    unittest.main()

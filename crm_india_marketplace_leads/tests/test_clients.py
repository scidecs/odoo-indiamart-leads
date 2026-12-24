# -*- coding: utf-8 -*-
from datetime import datetime

from odoo.tests import BaseCase, tagged

from ..services import AuthError, MarketplaceError, RateLimitError, TemporaryError, phone_key
from ..services.base import quantity_from_text
from ..services.indiamart import ENDPOINT, IndiaMartClient, format_ist, parse_ist
from ..services.tradeindia import PAGE_SIZE, TradeIndiaClient
from .common import (INDIAMART_BAD_KEY, INDIAMART_NO_DATA, INDIAMART_TOO_FAST, FakeResponse, fake_http,
                     indiamart_ok, indiamart_row, tradeindia_row)


@tagged("post_install", "-at_install")
class TestHelpers(BaseCase):

    def test_phone_key(self):
        for raw in ("+91-98765 43210", "098765-43210", "9876543210", "91 9876543210"):
            self.assertEqual(phone_key(raw), "9876543210", raw)
        self.assertEqual(phone_key("12345"), "")
        self.assertEqual(phone_key(None), "")

    def test_quantity_from_text(self):
        self.assertEqual(quantity_from_text("Need pipes\nQuantity : 500 Kg\nUsage: x"), "500 Kg")
        self.assertEqual(quantity_from_text("Qty- 20 pieces, urgent"), "20 pieces")
        self.assertEqual(quantity_from_text("no figure here"), "")

    def test_ist_round_trip(self):
        utc = datetime(2026, 12, 19, 4, 45, 0)
        self.assertEqual(format_ist(utc), "19-Dec-202610:15:00")
        self.assertEqual(parse_ist("2026-12-19 10:15:00"), utc)
        self.assertIsNone(parse_ist("garbage"))


@tagged("post_install", "-at_install")
class TestIndiaMartClient(BaseCase):

    def _client(self, key="KEY123"):
        return IndiaMartClient({"api_key": key})

    def test_success_normalises_rows(self):
        start, end = datetime(2026, 12, 19, 0, 0), datetime(2026, 12, 19, 6, 0)
        with fake_http(indiamart_ok(indiamart_row())) as calls:
            enquiries, window_end = self._client().fetch(start, end)
        self.assertEqual(window_end, end)
        self.assertEqual(calls[0]["url"], ENDPOINT)
        self.assertEqual(calls[0]["params"], {"glusr_crm_key": "KEY123",
                                              "start_time": "19-Dec-202605:30:00",
                                              "end_time": "19-Dec-202611:30:00"})
        enquiry = enquiries[0]
        self.assertEqual(enquiry["enquiry_id"], "2405123456")
        self.assertEqual(enquiry["enquiry_type"], "Direct enquiry")
        self.assertEqual(enquiry["enquiry_time"], datetime(2026, 12, 19, 4, 45))
        self.assertEqual(enquiry["product"], "MS Pipes")
        self.assertEqual(enquiry["quantity"], "500 Kg")
        self.assertIn("\n", enquiry["message"])
        self.assertEqual(enquiry["country_code"], "IN")
        self.assertEqual(enquiry["extra"]["Category"], "Mild Steel Pipes")

    def test_window_is_capped_at_seven_days(self):
        start, end = datetime(2026, 11, 1), datetime(2026, 12, 19)
        with fake_http(INDIAMART_NO_DATA) as calls:
            enquiries, window_end = self._client().fetch(start, end)
        self.assertEqual(enquiries, [])
        self.assertEqual(window_end, datetime(2026, 11, 8))
        self.assertEqual(calls[0]["params"]["end_time"], "08-Nov-202605:30:00")

    def test_placeholder_buyer_name_is_dropped(self):
        with fake_http(indiamart_ok(indiamart_row(SENDER_NAME="IndiaMART Buyer"))):
            enquiries, _end = self._client().fetch(datetime(2026, 12, 19), datetime(2026, 12, 19, 1))
        self.assertEqual(enquiries[0]["name"], "")

    def test_errors(self):
        window = (datetime(2026, 12, 19), datetime(2026, 12, 19, 1))
        with fake_http(INDIAMART_BAD_KEY), self.assertRaises(AuthError):
            self._client().fetch(*window)
        with fake_http(INDIAMART_TOO_FAST), self.assertRaises(RateLimitError):
            self._client().fetch(*window)
        with fake_http({"CODE": 400, "MESSAGE": "Invalid date range"}), self.assertRaises(MarketplaceError):
            self._client().fetch(*window)
        with fake_http(FakeResponse("<html>Bad gateway</html>", status=502)), self.assertRaises(MarketplaceError):
            self._client().fetch(*window)
        with self.assertRaises(AuthError):
            self._client(key="").fetch(*window)
        for answer in ({"CODE": 500, "MESSAGE": "Some Error Occured"}, FakeResponse("<html/>", status=503)):
            with fake_http(answer), self.assertRaises(TemporaryError):
                self._client().fetch(*window)

    def test_full_link_can_be_pasted(self):
        key = "gIhf+sb7/kev=="
        link = ENDPOINT + "?glusr_crm_key=" + key + "&start_time=01-Jan-2022&end_time=06-Jan-2022"
        encoded = link.replace(key, "gIhf%2Bsb7%2Fkev%3D%3D")
        for credentials in ({"api_key": link}, {"api_key": encoded}, {"api_key": "glusr_crm_key=" + key},
                            {"api_url": link}, {"api_key": key, "api_url": link}, {"api_key": key}):
            with fake_http(INDIAMART_NO_DATA) as calls:
                IndiaMartClient(credentials).fetch(datetime(2026, 12, 19), datetime(2026, 12, 19, 1))
            self.assertEqual(calls[0]["url"], ENDPOINT, credentials)
            self.assertEqual(calls[0]["params"], {"glusr_crm_key": key, "start_time": "19-Dec-202605:30:00",
                                                  "end_time": "19-Dec-202606:30:00"}, credentials)


@tagged("post_install", "-at_install")
class TestTradeIndiaClient(BaseCase):

    def _client(self):
        return TradeIndiaClient({"user_id": "U1", "profile_id": "P1", "api_key": "K1"})

    def test_success_and_params(self):
        start, end = datetime(2026, 12, 18, 20, 0), datetime(2026, 12, 19, 12, 0)
        with fake_http([tradeindia_row()]) as calls:
            enquiries, window_end = self._client().fetch(start, end)
        self.assertEqual(window_end, end)
        params = calls[0]["params"]
        self.assertEqual((params["userid"], params["profile_id"], params["key"]), ("U1", "P1", "K1"))
        self.assertEqual((params["from_date"], params["to_date"]), ("2026-12-19", "2026-12-19"))
        self.assertEqual(params["page_no"], 1)
        enquiry = enquiries[0]
        self.assertEqual(enquiry["enquiry_id"], "TI-778899")
        self.assertEqual(enquiry["company"], "Shah Packaging")
        self.assertEqual(enquiry["quantity"], "2000 Pieces")
        self.assertEqual(enquiry["country_code"], "IN")
        self.assertEqual(enquiry["enquiry_time"], datetime(2026, 12, 19, 11, 15))

    def test_paginates_until_short_page(self):
        page1 = [tradeindia_row(rfi="R%s" % i, mobile="98%08d" % i) for i in range(PAGE_SIZE)]
        page2 = [tradeindia_row(rfi="LAST")]
        with fake_http(page1, {"data": page2}) as calls:
            enquiries, _end = self._client().fetch(datetime(2026, 12, 19), datetime(2026, 12, 19, 1))
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1]["params"]["page_no"], 2)
        self.assertEqual(len(enquiries), PAGE_SIZE + 1)

    def test_errors_and_empty(self):
        window = (datetime(2026, 12, 19), datetime(2026, 12, 19, 1))
        with fake_http({"error": "Invalid key"}), self.assertRaises(AuthError):
            self._client().fetch(*window)
        with fake_http(FakeResponse({}, status=403)), self.assertRaises(AuthError):
            self._client().fetch(*window)
        with fake_http("No inquiries found"):
            self.assertEqual(self._client().fetch(*window)[0], [])
        with fake_http([]):
            self.assertEqual(self._client().fetch(*window)[0], [])
        with self.assertRaises(AuthError):
            TradeIndiaClient({"user_id": "U1"}).fetch(*window)

    def test_full_link_can_be_pasted(self):
        link = "https://www.tradeindia.com/utils/my_inquiry.html?userid=U9&profile_id=P9&key=K9&from_date=2020-01-01"
        with fake_http([]) as calls:
            TradeIndiaClient({"api_url": link}).fetch(datetime(2026, 12, 19), datetime(2026, 12, 19, 1))
        params = calls[0]["params"]
        self.assertNotIn("?", calls[0]["url"])
        self.assertEqual((params["userid"], params["profile_id"], params["key"]), ("U9", "P9", "K9"))
        self.assertEqual(params["from_date"], "2026-12-19")

# -*- coding: utf-8 -*-
"""Fake marketplace HTTP answers. No test ever reaches the internet."""
import json
from contextlib import contextmanager
from unittest.mock import patch


class FakeResponse:
    def __init__(self, payload, status=200):
        self.status_code = status
        self._payload = payload

    def json(self):
        if isinstance(self._payload, (dict, list)):
            return json.loads(json.dumps(self._payload))
        raise ValueError("not json")

    @property
    def text(self):
        return self._payload if isinstance(self._payload, str) else json.dumps(self._payload)


@contextmanager
def fake_http(*responses):
    """Patch ``requests.get`` used by the clients; record every call."""
    queue = list(responses)
    calls = []

    def fake_get(url, params=None, timeout=None, headers=None):
        calls.append({"url": url, "params": dict(params or {})})
        if not queue:
            raise AssertionError("Unexpected extra HTTP call to %s" % url)
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item if isinstance(item, FakeResponse) else FakeResponse(item)

    with patch("odoo.addons.crm_india_marketplace_leads.services.base.requests.get", side_effect=fake_get):
        yield calls


def indiamart_row(qid="2405123456", mobile="+91-9876543210", **over):
    row = {
        "UNIQUE_QUERY_ID": qid,
        "QUERY_TYPE": "W",
        "QUERY_TIME": "2026-12-19 10:15:00",
        "SENDER_NAME": "Ramesh Kumar",
        "SENDER_MOBILE": mobile,
        "SENDER_EMAIL": "ramesh@example.com",
        "SUBJECT": "Requirement for MS Pipes",
        "SENDER_COMPANY": "Kumar Traders",
        "SENDER_ADDRESS": "Plot 12, MIDC Bhosari",
        "SENDER_CITY": "Pune",
        "SENDER_STATE": "Maharashtra",
        "SENDER_PINCODE": "411026",
        "SENDER_COUNTRY_ISO": "IN",
        "SENDER_MOBILE_ALT": "",
        "SENDER_PHONE": "",
        "QUERY_PRODUCT_NAME": "MS Pipes",
        "QUERY_MESSAGE": "I need MS pipes.\\nQuantity : 500 Kg\\nUsage: construction",
        "QUERY_MCAT_NAME": "Mild Steel Pipes",
    }
    row.update(over)
    return row


def indiamart_ok(*rows):
    return {"CODE": 200, "STATUS": "SUCCESS", "MESSAGE": "", "TOTAL_RECORDS": len(rows), "RESPONSE": list(rows)}


INDIAMART_NO_DATA = {"CODE": 204, "STATUS": "FAILURE", "MESSAGE": "There are no leads in the given time duration.",
                     "TOTAL_RECORDS": 0, "RESPONSE": []}
INDIAMART_BAD_KEY = {"CODE": 401, "STATUS": "FAILURE", "MESSAGE": "Invalid key", "TOTAL_RECORDS": 0,
                     "RESPONSE": []}
INDIAMART_TOO_FAST = {"CODE": 429, "STATUS": "FAILURE",
                      "MESSAGE": "It is advised to hit this API once in every 5 minutes",
                      "TOTAL_RECORDS": 0, "RESPONSE": []}


def tradeindia_row(rfi="TI-778899", mobile="09812345678", **over):
    row = {
        "rfi_id": rfi,
        "sender_name": "Sunita Shah",
        "sender_co": "Shah Packaging",
        "sender_mobile": mobile,
        "sender_email": "sunita@example.com",
        "sender_city": "Ahmedabad",
        "sender_state": "Gujarat",
        "sender_country": "India",
        "subject": "Corrugated boxes",
        "product_name": "Corrugated Box",
        "quantity": "2000 Pieces",
        "message": "Please quote for 3 ply boxes",
        "generated_date": "2026-12-19",
        "generated_time": "16:45:00",
        "inquiry_type": "Direct",
    }
    row.update(over)
    return row

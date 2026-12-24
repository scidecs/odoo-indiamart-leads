# -*- coding: utf-8 -*-
"""IndiaMART Lead Manager Pull API (CRM API v2).

Reference: https://help.indiamart.com/knowledge-base/lms-crm-integration-v2/

* GET ``mapi.indiamart.com/wservce/crm/crmListing/v2/`` with ``glusr_crm_key``,
  ``start_time`` and ``end_time`` (IST, ``DD-Mon-YYYYHH:MM:SS``).
* At most 7 days per call and the last 365 days; one call every 5 minutes
  (more than 5 calls in a minute blocks the key for 15 minutes).
* Answer: ``CODE``, ``STATUS``, ``MESSAGE``, ``TOTAL_RECORDS``, ``RESPONSE``.
  Codes: 200 ok, 204 no leads, 400 bad window, 401 bad/expired key, 429 too fast.
"""
from datetime import datetime

from .base import (AuthError, BaseClient, IST_OFFSET, MarketplaceError, MissingKeyError, RateLimitError,
                   TemporaryError, clean, quantity_from_text, split_link, split_window, unescape_message)

ENDPOINT = "https://mapi.indiamart.com/wservce/crm/crmListing/v2/"

QUERY_TYPES = {
    "W": "Direct enquiry",
    "B": "Buy lead",
    "P": "Phone call (PNS)",
    "BIZ": "Catalogue view",
    "WA": "WhatsApp enquiry",
}

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def format_ist(utc_dt):
    """Naive UTC datetime -> IndiaMART's ``06-Jan-202209:00:00`` (IST)."""
    ist = utc_dt + IST_OFFSET
    return "%02d-%s-%04d%02d:%02d:%02d" % (ist.day, _MONTHS[ist.month - 1], ist.year,
                                          ist.hour, ist.minute, ist.second)


def parse_ist(text):
    """IndiaMART ``QUERY_TIME`` (IST) -> naive UTC datetime, or ``None``."""
    text = clean(text)
    for fmt in ("%Y-%m-%d %H:%M:%S", "%d-%b-%Y %H:%M:%S", "%d-%b-%Y%H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt) - IST_OFFSET
        except ValueError:
            continue
    return None


def normalise(row):
    """One IndiaMART ``RESPONSE`` row -> normalised enquiry dict."""
    def g(*keys):
        for key in keys:
            value = clean(row.get(key))
            if value:
                return value
        return ""

    message = unescape_message(row.get("QUERY_MESSAGE"))
    subject = g("SUBJECT")
    query_type = g("QUERY_TYPE")
    extra = {}
    for label, key in (("Alternate mobile", "SENDER_MOBILE_ALT"), ("Alternate email", "SENDER_EMAIL_ALT"),
                       ("Alternate phone", "SENDER_PHONE_ALT"), ("Category", "QUERY_MCAT_NAME"),
                       ("Call duration (s)", "CALL_DURATION"), ("Received on", "RECEIVER_MOBILE")):
        value = g(key)
        if value:
            extra[label] = value
    name = g("SENDER_NAME")
    return {
        "enquiry_id": g("UNIQUE_QUERY_ID"),
        "enquiry_type": QUERY_TYPES.get(query_type, query_type),
        "enquiry_time": parse_ist(row.get("QUERY_TIME")),
        "name": "" if name == "IndiaMART Buyer" else name,
        "company": g("SENDER_COMPANY"),
        "mobile": g("SENDER_MOBILE"),
        "phone": g("SENDER_PHONE"),
        "email": g("SENDER_EMAIL"),
        "address": g("SENDER_ADDRESS"),
        "city": g("SENDER_CITY"),
        "state": g("SENDER_STATE"),
        "pincode": g("SENDER_PINCODE"),
        "country_code": g("SENDER_COUNTRY_ISO").upper()[:2],
        "product": g("QUERY_PRODUCT_NAME", "QUERY_MCAT_NAME") or subject,
        "quantity": g("QUERY_QUANTITY") or quantity_from_text(message, subject),
        "subject": subject,
        "message": message,
        "extra": extra,
    }


class IndiaMartClient(BaseClient):
    marketplace = "indiamart"

    def _key_and_address(self):
        """The key and the bare address, also when IndiaMART's full link was pasted in either field."""
        address, link = split_link(self.credentials.get("api_url"))
        key = clean(self.credentials.get("api_key"))
        if "glusr_crm_key=" in key or "://" in key:
            text = key if "?" in key else "?" + key
            key = split_link(text)[1].get("glusr_crm_key", "")
        return key or link.get("glusr_crm_key", ""), address or ENDPOINT

    def fetch(self, start, end):
        key, address = self._key_and_address()
        if not key:
            raise MissingKeyError("Enter the IndiaMART CRM (Pull API) key first.")
        start, end = split_window(start, end)
        params = {"glusr_crm_key": key, "start_time": format_ist(start), "end_time": format_ist(end)}
        status, data = self._get(address, params)
        if not isinstance(data, dict):
            if status == 429:
                raise RateLimitError("IndiaMART: too many requests (HTTP 429). The next run will retry.")
            if status >= 500:
                raise TemporaryError("IndiaMART is not available (HTTP %s). The next run will retry." % status)
            raise MarketplaceError("IndiaMART returned HTTP %s and no JSON. Check the API Link." % status)
        code = str(data.get("CODE") or status)
        message = clean(data.get("MESSAGE")) or clean(data.get("STATUS"))
        if code == "204":
            return [], end
        if code == "401":
            raise AuthError("IndiaMART refused the key (401): %s Generate a new key in Lead Manager "
                            "> Import/Export Leads > Pull API and paste it here." % (message.rstrip(".") + "."))
        if code == "429":
            raise RateLimitError("IndiaMART rate limit (429): %s" % message)
        if code.startswith("5"):
            raise TemporaryError("IndiaMART error %s: %s. The next run will retry." % (code, message.rstrip(".")))
        if code != "200":
            raise MarketplaceError("IndiaMART error %s: %s" % (code, message))
        rows = data.get("RESPONSE") or []
        if isinstance(rows, dict):
            rows = [rows]
        enquiries = [normalise(row) for row in rows if isinstance(row, dict)]
        return [e for e in enquiries if e["enquiry_id"]], end

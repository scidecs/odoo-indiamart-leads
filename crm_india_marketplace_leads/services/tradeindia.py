# -*- coding: utf-8 -*-
"""TradeIndia "My Inquiry API".

TradeIndia shows paid sellers an API link with a User ID, Profile ID and Key under
My Profile > Inquiries & Contacts > My Inquiry API. There is no public reference,
so this client:

* uses the API link the seller pastes (defaulting to the link CRM vendors use),
* sends ``userid``, ``profile_id``, ``key``, ``from_date``, ``to_date`` (IST dates,
  ``YYYY-MM-DD``), ``limit`` and ``page_no``,
* reads the answer tolerantly: a list of enquiries, or a dict wrapping one, with
  several accepted names for each field.

Check the result with a real TradeIndia account before relying on it.
"""
from datetime import datetime

from .base import (AuthError, BaseClient, IST_OFFSET, MarketplaceError, MissingKeyError, RateLimitError,
                   TemporaryError, clean, quantity_from_text, split_link, split_window, unescape_message)

ENDPOINT = "https://www.tradeindia.com/utils/my_inquiry.html"
PAGE_SIZE = 100
MAX_PAGES = 20

_FIELDS = {
    "enquiry_id": ("rfi_id", "inquiry_id", "enquiry_id", "id", "query_id"),
    "name": ("sender_name", "name", "buyer_name"),
    "company": ("sender_co", "sender_company", "company", "company_name"),
    "mobile": ("sender_mobile", "mobile", "mobile_number", "sender_mobile_no"),
    "phone": ("landline_number", "sender_phone", "phone"),
    "email": ("sender_email", "email"),
    "address": ("address", "sender_address"),
    "city": ("sender_city", "city"),
    "state": ("sender_state", "state"),
    "pincode": ("pincode", "sender_pincode", "pin_code", "zip"),
    "country": ("sender_country", "country"),
    "product": ("product_name", "product", "prod_name"),
    "quantity": ("quantity", "qty", "order_quantity"),
    "subject": ("subject", "inquiry_subject"),
    "message": ("message", "inquiry_message", "description"),
    "type": ("inquiry_type", "source", "type"),
}

_COUNTRY_CODES = {"india": "IN", "in": "IN", "bharat": "IN"}


def _get(row, field):
    for key in _FIELDS[field]:
        value = clean(row.get(key))
        if value:
            return value
    return ""


def parse_time(row):
    date_text = clean(row.get("generated_date") or row.get("inquiry_date") or row.get("date"))
    time_text = clean(row.get("generated_time") or row.get("inquiry_time") or row.get("time"))
    text = ("%s %s" % (date_text, time_text)).strip() or clean(row.get("generated"))
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d-%m-%Y %H:%M:%S", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(text, fmt) - IST_OFFSET
        except ValueError:
            continue
    return None


def normalise(row):
    message = unescape_message(_get(row, "message"))
    subject = _get(row, "subject")
    country = _get(row, "country")
    return {
        "enquiry_id": _get(row, "enquiry_id"),
        "enquiry_type": _get(row, "type"),
        "enquiry_time": parse_time(row),
        "name": _get(row, "name"),
        "company": _get(row, "company"),
        "mobile": _get(row, "mobile"),
        "phone": _get(row, "phone"),
        "email": _get(row, "email"),
        "address": _get(row, "address"),
        "city": _get(row, "city"),
        "state": _get(row, "state"),
        "pincode": _get(row, "pincode"),
        "country_code": _COUNTRY_CODES.get(country.lower(), country.upper() if len(country) == 2 else ""),
        "product": _get(row, "product") or subject,
        "quantity": _get(row, "quantity") or quantity_from_text(message, subject),
        "subject": subject,
        "message": message,
        "extra": {"Country": country} if country and len(country) != 2 and country.lower() not in _COUNTRY_CODES else {},
    }


def _rows(data):
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("data", "inquiries", "inquiry", "RESPONSE", "response", "result"):
            if isinstance(data.get(key), list):
                return data[key]
        return []
    return []


class TradeIndiaClient(BaseClient):
    marketplace = "tradeindia"

    def fetch(self, start, end):
        creds = self.credentials
        # The link shown on My Inquiry API carries the credentials and its own dates.
        address, link = split_link(creds.get("api_url"))
        user_id = clean(creds.get("user_id")) or link.get("userid", "")
        profile_id = clean(creds.get("profile_id")) or link.get("profile_id", "")
        key = clean(creds.get("api_key")) or link.get("key", "")
        if not (user_id and profile_id and key):
            raise MissingKeyError("Enter the TradeIndia User ID, Profile ID and Key first.")
        start, end = split_window(start, end)
        params = dict(link)
        params.update({
            "userid": user_id, "profile_id": profile_id, "key": key,
            "from_date": (start + IST_OFFSET).strftime("%Y-%m-%d"),
            "to_date": (end + IST_OFFSET).strftime("%Y-%m-%d"),
            "limit": PAGE_SIZE,
        })
        enquiries = []
        for page in range(1, MAX_PAGES + 1):
            params["page_no"] = page
            status, data = self._get(address or ENDPOINT, dict(params))
            if status in (401, 403):
                raise AuthError("TradeIndia refused the credentials (HTTP %s)." % status)
            if status == 429:
                raise RateLimitError("TradeIndia rate limit (HTTP 429). The next run will retry.")
            if status >= 500:
                raise TemporaryError("TradeIndia is not available (HTTP %s). The next run will retry." % status)
            if status >= 400:
                raise MarketplaceError("TradeIndia returned HTTP %s." % status)
            if isinstance(data, dict) and not _rows(data):
                error = clean(data.get("error") or data.get("message") or data.get("msg"))
                if error and any(w in error.lower() for w in ("invalid", "unauthor", "key")):
                    raise AuthError("TradeIndia: %s" % error)
                if error and "no " not in error.lower():
                    raise MarketplaceError("TradeIndia: %s" % error)
            if isinstance(data, str):
                text = data.strip()
                if not text or text.lower().startswith("no "):
                    break
                raise MarketplaceError("TradeIndia returned an unexpected answer: %s" % text[:200])
            rows = [r for r in _rows(data) if isinstance(r, dict)]
            enquiries.extend(normalise(r) for r in rows)
            if len(rows) < PAGE_SIZE:
                break
        return [e for e in enquiries if e["enquiry_id"]], end

# -*- coding: utf-8 -*-
"""Shared helpers for the marketplace API clients.

Clients return *normalised enquiries*: plain dicts with these keys (all optional
except ``enquiry_id``)::

    enquiry_id, enquiry_type, enquiry_time (naive UTC datetime), name, company,
    mobile, phone, email, address, city, state, pincode, country_code,
    product, quantity, subject, message, extra (dict of other useful values)

They never touch the Odoo ORM, so they can be tested with a fake HTTP layer.
"""
import re
from datetime import timedelta

import requests

IST_OFFSET = timedelta(hours=5, minutes=30)  # India has no daylight saving time
HTTP_TIMEOUT = 30
MAX_WINDOW = timedelta(days=7)


class MarketplaceError(Exception):
    """The marketplace answered with an error we can show to the user."""


class AuthError(MarketplaceError):
    """The key or credentials were refused (wrong, expired or replaced)."""


class RateLimitError(MarketplaceError):
    """The marketplace asked us to slow down; retry at the next run."""


_QTY_RE = re.compile(r"(?:^|[\n\r,;|])\s*(?:quantity|qty|required quantity|order quantity)\s*[:\-=]\s*([^\n\r,;|]+)",
                     re.IGNORECASE)


def clean(value):
    """Strip a scalar value; turn empty/placeholder values into ``""``."""
    if value is None:
        return ""
    text = str(value).strip()
    return "" if text.lower() in ("null", "none", "-", "na", "n/a") else text


def unescape_message(text):
    """IndiaMART messages may carry literal escape sequences such as ``\\n``."""
    text = clean(text)
    for raw, real in (("\\r\\n", "\n"), ("\\n", "\n"), ("\\r", "\n"), ("\\t", " "), ("\\b", "")):
        text = text.replace(raw, real)
    return text.replace("\\\\", "\\")


def quantity_from_text(*texts):
    """Find a 'Quantity: 100 Piece' style value in free text."""
    for text in texts:
        match = _QTY_RE.search("\n" + (text or ""))
        if match:
            return match.group(1).strip()[:64]
    return ""


def phone_key(number):
    """Comparable form of an Indian phone number: its last 10 digits.

    ``+91-98765 43210``, ``098765-43210`` and ``9876543210`` all give
    ``9876543210``. Numbers with fewer than 8 digits give ``""``.
    """
    digits = re.sub(r"\D", "", number or "")
    if len(digits) < 8:
        return ""
    return digits[-10:]


def split_window(start, end, max_window=MAX_WINDOW):
    """First window of at most ``max_window`` from ``start`` towards ``end``."""
    return start, min(end, start + max_window)


def http_get(url, params, timeout=HTTP_TIMEOUT):
    """GET ``url`` and return ``(status_code, parsed_json_or_text)``."""
    try:
        response = requests.get(url, params=params, timeout=timeout,
                                headers={"Accept": "application/json",
                                         "User-Agent": "Odoo-crm_india_marketplace_leads"})
    except requests.RequestException as exc:
        raise MarketplaceError("Could not reach %s: %s" % (url.split("?")[0], exc)) from exc
    try:
        return response.status_code, response.json()
    except ValueError:
        return response.status_code, response.text


class BaseClient:
    marketplace = None
    #: Minimum gap between two calls with the same key.
    min_interval = timedelta(minutes=5)

    def __init__(self, credentials, get=None):
        self.credentials = credentials
        self._get = get or http_get

    def fetch(self, start, end):  # pragma: no cover - abstract
        """Return ``(enquiries, window_end)`` for enquiries in [start, end]."""
        raise NotImplementedError

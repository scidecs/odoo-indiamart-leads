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
from urllib.parse import quote, quote_plus, unquote, urlsplit

import requests

IST_OFFSET = timedelta(hours=5, minutes=30)  # India has no daylight saving time
HTTP_TIMEOUT = 30
MAX_WINDOW = timedelta(days=7)


class MarketplaceError(Exception):
    """The marketplace answered with an error we can show to the user.

    ``reason`` is a fixed category (see ``ERROR_REASONS`` on the account), never free text.
    """
    reason = "request_refused"


class AuthError(MarketplaceError):
    """The key or credentials were refused (wrong, expired or replaced)."""
    reason = "key_refused"


class MissingKeyError(AuthError):
    """No usable key was entered."""
    reason = "key_missing"


class RateLimitError(MarketplaceError):
    """The marketplace asked us to slow down; retry at the next run."""
    reason = "rate_limited"


class TemporaryError(MarketplaceError):
    """Likely to pass by itself: the next run retries the same window."""
    reason = "server_error"


class NetworkError(TemporaryError):
    """The marketplace could not be reached."""
    reason = "no_connection"


_QTY_RE = re.compile(r"(?:^|[\n\r,;|])\s*(?:quantity|qty|required quantity|order quantity)\s*[:\-=]\s*([^\n\r,;|]+)",
                     re.IGNORECASE)


def clean(value):
    """Strip a scalar value; turn empty/placeholder values into ``""`` (``False`` is Odoo's empty field)."""
    if value is None or value is False:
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


def split_link(text):
    """``(address, {parameter: value})`` of a pasted API link.

    ``+`` is kept: IndiaMART keys contain it and its own examples do not encode it.
    """
    address, _sep, query = clean(text).partition("?")
    params = {}
    for part in query.split("#")[0].split("&"):
        name, sep, value = part.partition("=")
        if sep and name:
            params[name.strip()] = unquote(value).strip()
    return address.strip(), params


def redact(text, secrets):
    """Replace every secret in ``text``, plain or URL-encoded, with ``***``."""
    text = str(text or "")
    forms = set()
    for secret in secrets:
        secret = clean(secret)
        if len(secret) >= 4:
            forms.update((secret, quote(secret), quote(secret, safe=""), quote_plus(secret)))
    for form in sorted(forms, key=len, reverse=True):
        text = text.replace(form, "***")
    return text


def split_window(start, end, max_window=MAX_WINDOW):
    """First window of at most ``max_window`` from ``start`` towards ``end``."""
    return start, min(end, start + max_window)


def http_get(url, params, timeout=HTTP_TIMEOUT):
    """GET ``url`` and return ``(status_code, parsed_json_or_text)``.

    The text of a ``requests`` exception contains the full address with the API key, so it is
    never shown, stored or chained.
    """
    host = urlsplit(url).hostname or "the marketplace"
    problem = None
    try:
        response = requests.get(url, params=params, timeout=timeout,
                                headers={"Accept": "application/json",
                                         "User-Agent": "Odoo-crm_india_marketplace_leads"})
    except requests.Timeout:
        problem = NetworkError("%s did not answer in time. The next run will retry." % host)
    except requests.exceptions.SSLError:
        problem = NetworkError("No secure connection to %s: check this server's date, certificates and proxy. "
                               "The next run will retry." % host)
    except requests.ConnectionError:
        problem = NetworkError("Could not connect to %s: check this server's internet connection. "
                               "The next run will retry." % host)
    except requests.RequestException as exc:
        problem = MarketplaceError("The request to %s failed (%s). Check the API Link." % (host, type(exc).__name__))
    if problem:
        raise problem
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

# -*- coding: utf-8 -*-
from .base import (MarketplaceError, AuthError, RateLimitError, TemporaryError, phone_key, redact,  # noqa: F401
                   split_link)  # noqa: F401
from . import indiamart, tradeindia  # noqa: F401

CLIENTS = {
    "indiamart": indiamart.IndiaMartClient,
    "tradeindia": tradeindia.TradeIndiaClient,
}

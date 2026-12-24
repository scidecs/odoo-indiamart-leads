# Changelog

## 1.1.1 (24 December 2026)

- **Security:** when the marketplace could not be reached, the error message contained the API key
  and was saved on the account and in the sync log, where salespeople could read it. Credentials are
  now never part of an error message, and the upgrade removes them from existing entries. If you had
  connection errors before this version, generate a new key in Lead Manager.
- **Pasted links:** the full API link works in the API Key and API Link fields. Before, the key and
  dates were sent twice or the whole link was sent as the key, and the pull failed.
- **Empty key:** an account without a key now says so; before, the word "False" was sent as the key.
- **Will retry:** a dropped connection or a marketplace outage no longer shows as "Needs attention"
  at once, only after 4 failures in a row.
- **Update to-do:** when a newer version is out, each administrator gets one to-do per version with the
  download link and steps. It is removed after the upgrade. The alert also shows on the account form.
- **Usage reporting:** now includes the number of accounts per type of pull error (for example "key
  refused" or "no connection"), never the message or the key.

## 1.1.0 (21 December 2026)

- **Updates & Alerts** (CRM > Configuration > India Marketplaces > Updates & Alerts): shows when a newer version or a critical bug fix is
  waiting for this database. Register an email and phone / WhatsApp (optional) to be told about
  critical fixes.
- **Usage reporting:** to check for updates the app reports once a day to Scidecs: an install ID,
  the Odoo address, the Odoo company names and country, Odoo and app versions, user counts,
  the number of marketplace accounts per marketplace and state, assignment rules and enquiries by outcome, and the alert contact if entered. Never enquiry or buyer details, lead data, API keys or passwords.
  Turn it off on the same screen.

## 1.0.0 — 2026-12-20

First release, for Odoo 18, 19 and 20 (Community and Enterprise).

### Added
- Marketplace accounts per company for IndiaMART (Lead Manager Pull API v2) and TradeIndia
  (My Inquiry API, beta), with keys visible to Sales Administrators only.
- Scheduled pull (cron every 5 minutes, per-account interval, minimum 5 minutes) and a Pull Now button.
- Lead creation with product, quantity, buyer details, message, enquiry ID and type, marketplace and UTM source.
- Dedupe by enquiry ID (unique per company) and by phone number within a set number of days.
- Assignment rules by marketplace, account, product keywords, state and city, with round-robin.
- Sync log per pull and an enquiry register with retry for failed enquiries.
- Store page with the Scidecs "Get help" section (mailto button, WhatsApp number and QR code), and
  "Need help? Free consultation" links in CRM Settings and on the marketplace account form.

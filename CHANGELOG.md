# Changelog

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

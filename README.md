# India Marketplace Leads for Odoo

Free Odoo app by [Scidecs](https://www.scidecs.com) that pulls B2B buyer enquiries from
**IndiaMART** and **TradeIndia** into **Odoo CRM** as leads.

- Module: [`crm_india_marketplace_leads`](crm_india_marketplace_leads/)
- Odoo 18, 19 and 20, Community and Enterprise (Odoo.sh or on-premise; Odoo Online does not allow third-party apps)
- Licence LGPL-3 · support hello@scidecs.com

## Features

| | |
|---|---|
| Accounts | One record per marketplace login, per company. Keys are visible to Sales Administrators only. |
| Scheduled pull | A cron job runs every 5 minutes and pulls each account when its own interval is due (default 15 min, minimum 5). **Pull Now** button for a manual pull. |
| Windows | Starts at *Next Pull Starts At*, overlaps the previous pull by 5 minutes (as IndiaMART recommends), at most 7 days per call and the last 365 days. Move the date back to back-fill. |
| Leads | Name `IndiaMART: <product> – <buyer company>`, contact, company, phone, email, street, city, PIN, state, country, the message and all details in Notes, UTM source = marketplace, account tags, and on a **Marketplace** tab: marketplace, account, enquiry ID, enquiry type, product, quantity. |
| Dedupe | 1. An enquiry ID is imported once per company (unique constraint). 2. If an open lead with the same phone (last 10 digits, so `+91-98765 43210` = `098765 43210`) was created in the last *N* days (default 30, 0 = off), the enquiry is posted on that lead instead of creating a new one. |
| Assignment | Rules checked by sequence; first match wins. Conditions: marketplace, accounts, product keywords (product/subject/message), states, cities. Round-robin across the rule's salespeople, plus a sales team. No match → the account's default salesperson/team; none → unassigned. |
| Sync log | One line per pull: window, fetched, new, merged, already imported, failed, error message. Pruned after 90 days. |
| Enquiry register | Every enquiry and what it became. A failed one keeps its raw data; **Retry** (or the next pull) processes it again. |
| Errors | Bad/expired key (IndiaMART 401) → account "Needs attention", window kept. No connection or marketplace down → "Will retry"; "Needs attention" after 4 failures in a row. Rate limit (429) → logged, retried next run. Keys never appear in error messages or logs. One failing account never stops the others. |

Menus: **CRM › Configuration › India Marketplaces** (Accounts, Assignment Rules, Enquiries, Sync Logs).
Leads search: filter *From IndiaMART / TradeIndia* and group by *Marketplace*.

## Marketplace APIs

**IndiaMART – Lead Manager Pull API v2** ([docs](https://help.indiamart.com/knowledge-base/lms-crm-integration-v2/)).
Paid sellers only. Key: Lead Manager › Import/Export Leads › Pull API. One call every 5 minutes; a
key unused for 7 days expires and a new key replaces the old one.

**TradeIndia – My Inquiry API** (beta). Paid sellers. User ID, Profile ID, Key (and the API link) are
shown under My Profile › Inquiries & Contacts › My Inquiry API. TradeIndia publishes no reference,
so the client sends `userid`, `profile_id`, `key`, `from_date`, `to_date`, `limit`, `page_no` to the
API link and reads several possible field names. **Check it against a real account before calling it
stable.**

**JustDial** is not included: it has no pull API, only a push to a URL that JustDial's team configures,
with an undocumented payload.

## Code layout

```
crm_india_marketplace_leads/
  services/      HTTP clients, no ORM: base.py (helpers, errors), indiamart.py, tradeindia.py
  models/        account (pull, dedupe, lead values), rule (assignment), enquiry, sync log, crm.lead fields, compat.py
  views/ data/ security/
  tests/         51 tests; every HTTP call is faked (tests/common.py)
  static/description/index.html   store page
```

## Versions and branches

The code is the same on 18, 19 and 20, one branch each (`18.0`, `19.0`, `20.0`); `main` holds the
Odoo 19 form. Only the access-rights files differ, because Odoo 20 replaced `ir.model.access` and
`ir.rule` with `ir.access`:

- `18.0`, `19.0`, `main`: `security/ir.model.access.csv` + `security/ir_rule_data.xml`
- `20.0`: `security/ir.access.csv`

## Running the tests

```bash
odoo-bin -c <conf> -d imart19_t -i crm_india_marketplace_leads --test-enable \
  --test-tags /crm_india_marketplace_leads --stop-after-init --no-http
```

Every push runs the tests on Odoo 18, 19 and 20 Community (GitHub Actions, "Odoo post-install tests").

## Store page and lead links

The Odoo Apps Store turns external links in `index.html` into plain text; only `mailto:`, YouTube and
apps.odoo.com links stay clickable. So the store page uses a `mailto:` button, the WhatsApp number as
text with a QR code (`static/description/assets/whatsapp_qr.png`) and www.scidecs.com/contact as text.
The clickable links live inside Odoo: CRM › Settings › *India Marketplace Leads*, the marketplace
account form and Updates & Alerts. The manifest `website` is the Scidecs contact page.

## Usage reporting and update alerts

From 1.1.0 the app reports once a day to Scidecs, and after install, upgrade or a change of the
alert contact, so it can show update and critical-fix alerts in *CRM > Configuration > India Marketplaces > Updates & Alerts*. From 1.1.1 the alert is also on the
marketplace account form, and each administrator gets one to-do per new version, removed after the upgrade.

After an install or upgrade from Apps, an administrator is asked once for an email or phone number for
update alerts and set-up help. *Skip* sends no contact details and you are not asked again. The daily
usage report is separate: see it, or turn it off, in Updates & Alerts.

Sent: an install ID (a hash of the database UUID), the Odoo address (`web.base.url`), the Odoo
company names and the main company's country, Odoo and app versions and edition, the number of
companies and internal users, the number of marketplace accounts per marketplace, state and type of pull error, assignment rules and enquiries by outcome, and the alert contact name, email and phone
only if someone entered them.

Never sent: enquiry or buyer details, lead data, API keys or passwords.

Choose *Off* on that screen to stop it; nothing is then sent and no alerts are shown. A failed
request never affects the app. The code is in `crm_india_marketplace_leads/models/scidecs_usage.py`.

## Help

Set-up, custom lead sources or a CRM roll-out: [www.scidecs.com/contact](https://www.scidecs.com/contact?source=odoo-apps-indiamart),
WhatsApp [+91 80951 95951](https://wa.me/918095195951), hello@scidecs.com.

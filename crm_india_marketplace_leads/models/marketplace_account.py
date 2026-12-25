# -*- coding: utf-8 -*-
import json
import logging
from datetime import timedelta

from markupsafe import Markup, escape

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from ..services import CLIENTS, MarketplaceError, RateLimitError, TemporaryError, phone_key, redact, split_link

_logger = logging.getLogger(__name__)

MARKETPLACES = [("indiamart", "IndiaMART"), ("tradeindia", "TradeIndia")]
MARKETPLACE_LABELS = dict(MARKETPLACES)
#: Overlap between two pulls, as IndiaMART recommends (start = last end - 5 min).
OVERLAP = timedelta(minutes=5)
#: IndiaMART serves at most the last 365 days.
MAX_HISTORY = timedelta(days=364)
#: Temporary failures in a row before an account needs attention.
MAX_TEMPORARY_FAILURES = 4
ERROR_REASONS = [
    ("key_missing", "No key entered"),
    ("key_refused", "Key refused"),
    ("request_refused", "Request refused"),
    ("no_connection", "No connection"),
    ("server_error", "Marketplace not available"),
]


class CrmMarketplaceAccount(models.Model):
    _name = "crm.marketplace.account"
    _description = "Marketplace Lead Account"
    _order = "company_id, sequence, id"

    name = fields.Char(required=True, help="For example 'IndiaMART – main login'.")
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company,
                                 index=True)
    marketplace = fields.Selection(MARKETPLACES, required=True, default="indiamart")

    api_key = fields.Char(string="API Key", copy=False, groups="sales_team.group_sale_manager",
                          help="IndiaMART: the CRM (Pull API) key from Lead Manager > Import/Export Leads > "
                               "Pull API.\nTradeIndia: the Key shown on My Inquiry API.")
    tradeindia_user_id = fields.Char(string="TradeIndia User ID", copy=False,
                                     groups="sales_team.group_sale_manager")
    tradeindia_profile_id = fields.Char(string="TradeIndia Profile ID", copy=False,
                                        groups="sales_team.group_sale_manager")
    api_url = fields.Char(string="API Link", groups="sales_team.group_sale_manager",
                          help="Leave empty to use the standard address. For TradeIndia, paste the API link "
                               "shown on My Inquiry API if it differs.")

    interval_minutes = fields.Integer(string="Pull Every (minutes)", default=15, required=True,
                                      help="IndiaMART allows one call every 5 minutes per key.")
    sync_from = fields.Datetime(string="Next Pull Starts At",
                                default=lambda self: fields.Datetime.now() - timedelta(days=1),
                                help="Enquiries received after this moment are pulled next. Move it back to "
                                     "re-import older enquiries (duplicates are skipped). Up to 7 days are "
                                     "pulled per run.")
    last_call_at = fields.Datetime(string="Last API Call", readonly=True, copy=False)
    state = fields.Selection([("new", "Not pulled yet"), ("ok", "Working"), ("retry", "Will retry"),
                              ("error", "Needs attention")],
                             string="Status", default="new", readonly=True, copy=False)
    error_reason = fields.Selection(ERROR_REASONS, readonly=True, copy=False)
    temporary_failures = fields.Integer(readonly=True, copy=False)
    last_error = fields.Text(readonly=True, copy=False)

    team_id = fields.Many2one("crm.team", string="Default Sales Team",
                              help="Used when no assignment rule matches.")
    user_id = fields.Many2one("res.users", string="Default Salesperson",
                              domain="[('share', '=', False)]",
                              help="Used when no assignment rule matches. Leave empty to leave leads unassigned.")
    tag_ids = fields.Many2many("crm.tag", string="Tags", help="Added to every lead from this account.")
    phone_dedupe_days = fields.Integer(
        string="Merge Same Phone Within (days)", default=30,
        help="When an open lead with the same phone number was created within this many days, the new "
             "enquiry is added to that lead as a note instead of creating another lead. 0 turns this off.")

    lead_count = fields.Integer(compute="_compute_counts")
    log_count = fields.Integer(compute="_compute_counts")
    update_notice = fields.Html(compute="_compute_update_notice", sanitize=False,
                                groups="sales_team.group_sale_manager")

    def _compute_update_notice(self):
        notice = self.env["crm.marketplace.usage"]._notice_html()
        for account in self:
            account.update_notice = notice

    @api.constrains("interval_minutes")
    def _check_interval(self):
        for account in self:
            if account.interval_minutes < 5:
                raise ValidationError(_("Pull at most every 5 minutes: IndiaMART blocks keys that call faster."))

    @api.constrains("phone_dedupe_days")
    def _check_dedupe_days(self):
        if any(a.phone_dedupe_days < 0 for a in self):
            raise ValidationError(_("The phone merge window cannot be negative."))

    def _compute_counts(self):
        Lead = self.env["crm.lead"].with_context(active_test=False)
        Log = self.env["crm.marketplace.sync.log"]
        for account in self:
            account.lead_count = Lead.search_count([("marketplace_account_id", "=", account.id)])
            account.log_count = Log.search_count([("account_id", "=", account.id)])

    # ------------------------------------------------------------------ actions
    def action_pull_now(self):
        self.ensure_one()
        log = self._pull(trigger="manual")
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("%s pull", self.name),
                "message": log.summary if log else _("Nothing to pull yet."),
                "type": {"error": "danger", "retry": "warning", "rate_limited": "warning",
                         "partial": "warning"}.get(
                    log.state if log else "", "success"),
                "sticky": bool(log and log.state in ("error", "partial")),
                "next": {"type": "ir.actions.act_window_close"},
            },
        }

    def action_view_leads(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Leads from %s", self.name),
            "res_model": "crm.lead",
            "view_mode": "list,kanban,form",
            "views": [(False, "list"), (False, "kanban"), (False, "form")],
            "domain": [("marketplace_account_id", "=", self.id)],
            "context": {"create": False},
        }

    def action_view_logs(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "crm_india_marketplace_leads.action_crm_marketplace_sync_log")
        action["domain"] = [("account_id", "=", self.id)]
        return action

    # ------------------------------------------------------------------ cron
    @api.model
    def _cron_pull_all(self):
        now = fields.Datetime.now()
        for account in self.sudo().search([]):
            if account.last_call_at and account.last_call_at + timedelta(minutes=account.interval_minutes) > now:
                continue
            try:
                with self.env.cr.savepoint():
                    account._pull(trigger="cron")
            except Exception:  # never let one account stop the others
                _logger.exception("Marketplace pull failed for account %s", account.id)

    @api.model
    def _cron_prune_logs(self, days=90):
        limit = fields.Datetime.now() - timedelta(days=days)
        self.env["crm.marketplace.sync.log"].sudo().search([("create_date", "<", limit)]).unlink()

    # ------------------------------------------------------------------ pull
    def _client(self):
        self.ensure_one()
        account = self.sudo()
        credentials = {
            "api_key": account.api_key,
            "user_id": account.tradeindia_user_id,
            "profile_id": account.tradeindia_profile_id,
            "api_url": account.api_url,
        }
        return CLIENTS[self.marketplace](credentials)

    def _secrets(self):
        """Every credential of this account, also those inside a pasted link."""
        account = self.sudo()
        secrets = [account.api_key, account.tradeindia_user_id, account.tradeindia_profile_id]
        for text in (account.api_key, account.api_url):
            params = split_link(text)[1]
            secrets += [params.get(name) for name in ("glusr_crm_key", "key", "userid", "profile_id")]
        return [secret for secret in secrets if secret]

    def _pull_failed(self, exc, log_vals):
        """Record a failed pull on the account and in the sync log, without any credential."""
        account = self.sudo()
        message = redact(exc, account._secrets())
        temporary = isinstance(exc, TemporaryError)
        failures = account.temporary_failures + 1 if temporary else 0
        state = "retry" if temporary and failures < MAX_TEMPORARY_FAILURES else "error"
        if temporary and account.state == "error" and account.error_reason not in ("no_connection", "server_error"):
            # A refused key still needs attention when the connection drops as well: keep that message.
            account.temporary_failures = failures
        else:
            account.write({"state": state, "last_error": message, "error_reason": exc.reason,
                           "temporary_failures": failures})
        return self.env["crm.marketplace.sync.log"].sudo().create(dict(log_vals, state=state, message=message))

    def _pull(self, trigger="cron"):
        """Pull one window of enquiries and turn them into leads. Returns the sync log."""
        self.ensure_one()
        account = self.sudo()
        now = fields.Datetime.now()
        client = self._client()
        if account.last_call_at and account.last_call_at + client.min_interval > now:
            wait = account.last_call_at + client.min_interval - now
            message = _("%(market)s allows one call every %(minutes)s minutes. Try again in %(sec)s seconds.",
                        market=MARKETPLACE_LABELS[self.marketplace],
                        minutes=int(client.min_interval.total_seconds() // 60),
                        sec=int(wait.total_seconds()) + 1)
            if trigger == "manual":
                raise UserError(message)
            return self.env["crm.marketplace.sync.log"]

        start = account.sync_from or (now - timedelta(days=1))
        if account.last_call_at:
            start -= OVERLAP
        start = max(start, now - MAX_HISTORY)
        if start >= now:
            return self.env["crm.marketplace.sync.log"]

        Log = self.env["crm.marketplace.sync.log"].sudo()
        log_vals = {"account_id": account.id, "trigger": trigger, "window_start": start}
        account.last_call_at = now
        try:
            enquiries, window_end = client.fetch(start, now)
        except RateLimitError as exc:
            return Log.create(dict(log_vals, state="rate_limited", message=redact(exc, account._secrets())))
        except MarketplaceError as exc:
            return account._pull_failed(exc, log_vals)

        log = Log.create(dict(log_vals, window_end=window_end, fetched=len(enquiries), state="running"))
        counts = {"created": 0, "merged": 0, "duplicate": 0, "failed": 0}
        for data in sorted(enquiries, key=lambda e: e.get("enquiry_time") or now):
            counts[account._process_enquiry(data, log)] += 1
        log.write({
            "created": counts["created"],
            "merged": counts["merged"],
            "duplicates": counts["duplicate"],
            "failed": counts["failed"],
            "state": "partial" if counts["failed"] else ("success" if enquiries else "no_data"),
        })
        # Failed enquiries are kept (with their data) for a retry, so the window moves on.
        account.write({"sync_from": window_end, "state": "ok", "last_error": False,
                       "error_reason": False, "temporary_failures": 0})
        return log

    def _process_enquiry(self, data, log=None):
        """Create or merge one normalised enquiry. Returns created/merged/duplicate/failed."""
        self.ensure_one()
        Enquiry = self.env["crm.marketplace.enquiry"].sudo().with_context(active_test=False)
        existing = Enquiry.search([
            ("company_id", "=", self.company_id.id),
            ("marketplace", "=", self.marketplace),
            ("enquiry_id", "=", data["enquiry_id"]),
        ], limit=1)
        if existing and existing.state != "failed":
            return "duplicate"
        enquiry_vals = {
            "account_id": self.id,
            "company_id": self.company_id.id,
            "marketplace": self.marketplace,
            "enquiry_id": data["enquiry_id"],
            "enquiry_type": data.get("enquiry_type") or False,
            "enquiry_time": data.get("enquiry_time") or False,
            "buyer_name": data.get("name") or data.get("company") or False,
            "buyer_phone": data.get("mobile") or data.get("phone") or False,
            "product": data.get("product") or False,
            "quantity": data.get("quantity") or False,
            "payload": json.dumps(data, default=str, ensure_ascii=False),
            "log_id": log.id if log else False,
        }
        try:
            with self.env.cr.savepoint():
                lead = self._find_phone_duplicate(data)
                if lead:
                    lead.message_post(body=self._enquiry_html(data, merged=True))
                    if not lead.marketplace:
                        lead.write({"marketplace": self.marketplace, "marketplace_account_id": self.id})
                    state = "merged"
                else:
                    lead = self.env["crm.lead"].create(self._prepare_lead_vals(data))
                    state = "created"
                enquiry_vals.update(state=state, lead_id=lead.id, error=False)
                if existing:
                    existing.write(enquiry_vals)
                else:
                    Enquiry.create(enquiry_vals)
            return state
        except Exception as exc:
            _logger.warning("Marketplace enquiry %s could not be processed: %s", data.get("enquiry_id"), exc)
            enquiry_vals.update(state="failed", error=str(exc)[:2000], lead_id=False)
            if existing:
                existing.write(enquiry_vals)
            else:
                Enquiry.create(enquiry_vals)
            return "failed"

    def _find_phone_duplicate(self, data):
        if not self.phone_dedupe_days:
            return self.env["crm.lead"]
        keys = {phone_key(data.get("mobile")), phone_key(data.get("phone"))} - {""}
        if not keys:
            return self.env["crm.lead"]
        since = fields.Datetime.now() - timedelta(days=self.phone_dedupe_days)
        return self.env["crm.lead"].search([
            ("company_id", "in", [self.company_id.id, False]),
            ("marketplace_phone_key", "in", list(keys)),
            ("create_date", ">=", since),
        ], order="create_date desc, id desc", limit=1)

    # ------------------------------------------------------------------ lead values
    @api.model
    def _utm_source(self, marketplace):
        name = MARKETPLACE_LABELS[marketplace]
        Source = self.env["utm.source"].sudo()
        return Source.search([("name", "=ilike", name)], limit=1) or Source.create({"name": name})

    def _prepare_lead_vals(self, data):
        self.ensure_one()
        label = MARKETPLACE_LABELS[self.marketplace]
        title = data.get("product") or data.get("subject") or _("Enquiry")
        who = data.get("company") or data.get("name")
        country = self.env["res.country"]
        code = data.get("country_code") or "IN"
        country = country.search([("code", "=", code)], limit=1)
        state = self.env["res.country.state"]
        if data.get("state") and country:
            state = state.search([("country_id", "=", country.id), ("name", "=ilike", data["state"])], limit=1)
        user, team = self.env["crm.marketplace.rule"]._assign(self, data)
        if not user and not team:
            user, team = self.user_id, self.team_id
        vals = {
            "name": ("%s: %s – %s" % (label, title, who) if who else "%s: %s" % (label, title))[:250],
            "contact_name": data.get("name") or False,
            "partner_name": data.get("company") or False,
            "email_from": data.get("email") or False,
            "phone": data.get("mobile") or data.get("phone") or False,
            "street": data.get("address") or False,
            "city": data.get("city") or False,
            "zip": data.get("pincode") or False,
            "country_id": country.id or False,
            "state_id": state.id or False,
            "description": self._enquiry_html(data),
            "source_id": self._utm_source(self.marketplace).id,
            "company_id": self.company_id.id,
            "user_id": user.id or False,
            "tag_ids": [(6, 0, self.tag_ids.ids)],
            "marketplace": self.marketplace,
            "marketplace_account_id": self.id,
            "marketplace_enquiry_id": data["enquiry_id"],
            "marketplace_enquiry_type": data.get("enquiry_type") or False,
            "marketplace_product": data.get("product") or False,
            "marketplace_quantity": data.get("quantity") or False,
        }
        if team:
            vals["team_id"] = team.id
        return vals

    def _enquiry_html(self, data, merged=False):
        label = MARKETPLACE_LABELS[self.marketplace]
        rows = [
            (_("Enquiry ID"), data.get("enquiry_id")),
            (_("Type"), data.get("enquiry_type")),
            (_("Received (UTC)"), data.get("enquiry_time")),
            (_("Product"), data.get("product")),
            (_("Quantity"), data.get("quantity")),
            (_("Subject"), data.get("subject") if data.get("subject") != data.get("product") else ""),
            (_("Buyer"), data.get("name")),
            (_("Company"), data.get("company")),
            (_("Mobile"), data.get("mobile")),
            (_("Phone"), data.get("phone") if data.get("phone") != data.get("mobile") else ""),
            (_("Email"), data.get("email")),
            (_("Location"), ", ".join(p for p in (data.get("city"), data.get("state"), data.get("pincode")) if p)),
        ] + list((data.get("extra") or {}).items())
        heading = (_("New %s enquiry for this lead", label) if merged else _("%s enquiry", label))
        html = Markup("<p><strong>%s</strong></p><ul>") % heading
        for key, value in rows:
            if value:
                html += Markup("<li><strong>%s:</strong> %s</li>") % (key, value)
        html += Markup("</ul>")
        if data.get("message"):
            html += Markup("<p>%s</p>") % Markup("<br/>").join(escape(line) for line in data["message"].splitlines())
        return html

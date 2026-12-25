# -*- coding: utf-8 -*-
from odoo import _, api, fields, models


class CrmMarketplaceSyncLog(models.Model):
    _name = "crm.marketplace.sync.log"
    _description = "Marketplace Sync Log"
    _order = "id desc"
    _rec_name = "account_id"

    account_id = fields.Many2one("crm.marketplace.account", required=True, ondelete="cascade", index=True)
    company_id = fields.Many2one(related="account_id.company_id", store=True, index=True)
    marketplace = fields.Selection(related="account_id.marketplace", store=True)
    trigger = fields.Selection([("cron", "Scheduled"), ("manual", "Manual")], default="cron", required=True)
    state = fields.Selection([
        ("running", "Running"),
        ("success", "Success"),
        ("no_data", "No new enquiries"),
        ("partial", "Some failed"),
        ("rate_limited", "Rate limited"),
        ("retry", "Will retry"),
        ("error", "Error"),
    ], string="Status", required=True, default="running")
    window_start = fields.Datetime(string="From")
    window_end = fields.Datetime(string="To")
    fetched = fields.Integer()
    created = fields.Integer(string="New Leads")
    merged = fields.Integer(string="Added to Existing")
    duplicates = fields.Integer(string="Already Imported")
    failed = fields.Integer()
    message = fields.Text()
    enquiry_ids = fields.One2many("crm.marketplace.enquiry", "log_id", string="Enquiries")
    summary = fields.Char(compute="_compute_summary")

    @api.depends("state", "fetched", "created", "merged", "duplicates", "failed", "message")
    def _compute_summary(self):
        for log in self:
            if log.state in ("error", "retry", "rate_limited"):
                log.summary = log.message
            else:
                log.summary = _("%(fetched)s enquiries: %(created)s new leads, %(merged)s added to existing "
                                "leads, %(dup)s already imported, %(failed)s failed.",
                                fetched=log.fetched, created=log.created, merged=log.merged,
                                dup=log.duplicates, failed=log.failed)

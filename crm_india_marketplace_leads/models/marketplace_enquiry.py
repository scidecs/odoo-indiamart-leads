# -*- coding: utf-8 -*-
import json

from odoo import _, fields, models
from odoo.exceptions import UserError

from . import compat
from .marketplace_account import MARKETPLACES


class CrmMarketplaceEnquiry(models.Model):
    """Every enquiry seen, so it is never imported twice and failures can be retried."""
    _name = "crm.marketplace.enquiry"
    _description = "Marketplace Enquiry"
    _order = "enquiry_time desc, id desc"
    _rec_name = "enquiry_id"

    account_id = fields.Many2one("crm.marketplace.account", required=True, ondelete="cascade", index=True)
    company_id = fields.Many2one("res.company", required=True, index=True)
    marketplace = fields.Selection(MARKETPLACES, required=True)
    enquiry_id = fields.Char(string="Enquiry ID", required=True, index=True)
    enquiry_type = fields.Char(string="Type")
    enquiry_time = fields.Datetime(string="Received")
    buyer_name = fields.Char(string="Buyer")
    buyer_phone = fields.Char(string="Phone")
    product = fields.Char()
    quantity = fields.Char()
    state = fields.Selection([("created", "New lead"), ("merged", "Added to existing lead"),
                              ("failed", "Failed")], string="Result", required=True, default="created")
    lead_id = fields.Many2one("crm.lead", ondelete="set null", index=True)
    log_id = fields.Many2one("crm.marketplace.sync.log", string="Sync Log", ondelete="set null")
    error = fields.Text()
    payload = fields.Text(help="The enquiry as received, kept so a failed one can be retried.")

    compat.sql_constraints(locals(), (
        "enquiry_unique",
        "UNIQUE(company_id, marketplace, enquiry_id)",
        "This marketplace enquiry was already imported for this company.",
    ))

    def action_retry(self):
        for enquiry in self.filtered(lambda e: e.state == "failed"):
            if not enquiry.payload:
                raise UserError(_("Enquiry %s has no saved data to retry.", enquiry.enquiry_id))
            data = json.loads(enquiry.payload)
            if data.get("enquiry_time"):
                data["enquiry_time"] = fields.Datetime.to_datetime(data["enquiry_time"][:19])
            enquiry.account_id._process_enquiry(data, enquiry.log_id)
        return True

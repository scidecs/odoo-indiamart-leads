# -*- coding: utf-8 -*-
from odoo import api, fields, models

from ..services import phone_key
from .marketplace_account import MARKETPLACES


class CrmLead(models.Model):
    _inherit = "crm.lead"

    marketplace = fields.Selection(MARKETPLACES, string="Marketplace", index=True, copy=False)
    marketplace_account_id = fields.Many2one("crm.marketplace.account", string="Marketplace Account",
                                             copy=False, ondelete="set null")
    marketplace_enquiry_id = fields.Char(string="Enquiry ID", index=True, copy=False)
    marketplace_enquiry_type = fields.Char(string="Enquiry Type", copy=False)
    marketplace_product = fields.Char(string="Enquired Product")
    marketplace_quantity = fields.Char(string="Enquired Quantity")
    marketplace_enquiry_ids = fields.One2many("crm.marketplace.enquiry", "lead_id", string="Marketplace Enquiries")
    marketplace_enquiry_count = fields.Integer(compute="_compute_marketplace_enquiry_count")
    marketplace_phone_key = fields.Char(compute="_compute_marketplace_phone_key", store=True, index=True,
                                        help="Last 10 digits of the phone number, used to merge enquiries.")

    @api.depends("phone")
    def _compute_marketplace_phone_key(self):
        for lead in self:
            lead.marketplace_phone_key = phone_key(lead.phone) or False

    def _compute_marketplace_enquiry_count(self):
        for lead in self:
            lead.marketplace_enquiry_count = len(lead.marketplace_enquiry_ids)

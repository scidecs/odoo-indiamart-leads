# -*- coding: utf-8 -*-
from odoo import api, fields, models

from .marketplace_account import MARKETPLACES


def _words(text):
    return [w.strip().lower() for w in (text or "").replace("\n", ",").split(",") if w.strip()]


class CrmMarketplaceRule(models.Model):
    _name = "crm.marketplace.rule"
    _description = "Marketplace Lead Assignment Rule"
    _order = "sequence, id"

    name = fields.Char(required=True)
    sequence = fields.Integer(default=10, help="Rules are checked from the top; the first match wins.")
    active = fields.Boolean(default=True)
    company_id = fields.Many2one("res.company", default=lambda self: self.env.company, index=True)
    marketplace = fields.Selection(MARKETPLACES, help="Leave empty for every marketplace.")
    account_ids = fields.Many2many("crm.marketplace.account", string="Accounts",
                                   help="Leave empty for every account.")
    product_keywords = fields.Char(
        help="Comma-separated words. The rule matches when one of them appears in the product, "
             "subject or message, for example: pipe, valve, fitting.")
    states = fields.Char(string="States", help="Comma-separated buyer states, for example: Maharashtra, Gujarat.")
    cities = fields.Char(help="Comma-separated buyer cities, for example: Pune, Mumbai.")
    user_ids = fields.Many2many("res.users", string="Salespeople", domain="[('share', '=', False)]",
                                help="Leads are shared among these salespeople in turn (round-robin).")
    team_id = fields.Many2one("crm.team", string="Sales Team")
    last_user_id = fields.Many2one("res.users", string="Last Assigned To", readonly=True, copy=False,
                                   help="Salesperson who received the previous lead from this rule.")

    def _matches(self, account, data):
        self.ensure_one()
        if self.marketplace and self.marketplace != account.marketplace:
            return False
        if self.account_ids and account not in self.account_ids:
            return False
        keywords = _words(self.product_keywords)
        if keywords:
            text = " ".join(data.get(k) or "" for k in ("product", "subject", "message")).lower()
            if not any(k in text for k in keywords):
                return False
        states = _words(self.states)
        if states and (data.get("state") or "").strip().lower() not in states:
            return False
        cities = _words(self.cities)
        if cities and (data.get("city") or "").strip().lower() not in cities:
            return False
        return True

    def _next_user(self):
        self.ensure_one()
        users = self.user_ids.filtered("active").sorted("id")
        if not users:
            return self.env["res.users"]
        later = users.filtered(lambda u: u.id > self.last_user_id.id) if self.last_user_id else users
        user = later[:1] or users[:1]
        self.sudo().last_user_id = user
        return user

    @api.model
    def _assign(self, account, data):
        """Return ``(user, team)`` from the first matching rule, or empty records."""
        rules = self.sudo().search([("company_id", "in", [account.company_id.id, False])])
        for rule in rules:
            if rule._matches(account, data):
                return rule._next_user(), rule.team_id
        return self.env["res.users"], self.env["crm.team"]

# -*- coding: utf-8 -*-
from datetime import datetime, timedelta
from unittest.mock import patch

from odoo import fields
from odoo.tests import TransactionCase, new_test_user, tagged

from .common import fake_http, indiamart_ok, indiamart_row

NOW = datetime(2026, 12, 20, 6, 0, 0)


@tagged("post_install", "-at_install")
class TestMarketplaceAssignment(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True, mail_notrack=True))
        cls.env["crm.marketplace.account"].search([]).write({"active": False})
        cls.env["crm.marketplace.rule"].search([]).write({"active": False})
        cls.alice = new_test_user(cls.env, login="iml_alice", groups="sales_team.group_sale_salesman")
        cls.bob = new_test_user(cls.env, login="iml_bob", groups="sales_team.group_sale_salesman")
        cls.carol = new_test_user(cls.env, login="iml_carol", groups="sales_team.group_sale_salesman")
        cls.team = cls.env["crm.team"].create({"name": "West Zone"})
        cls.account = cls.env["crm.marketplace.account"].create({
            "name": "IndiaMART", "marketplace": "indiamart", "api_key": "K",
            "sync_from": NOW - timedelta(hours=1), "user_id": cls.carol.id, "phone_dedupe_days": 0,
        })
        cls.Rule = cls.env["crm.marketplace.rule"]

    def _leads(self, *rows):
        with patch.object(fields.Datetime, "now", return_value=NOW), fake_http(indiamart_ok(*rows)):
            self.account._pull()
        return self.env["crm.lead"].search([("marketplace_account_id", "=", self.account.id)], order="id")

    def test_round_robin_by_keyword(self):
        self.Rule.create({"name": "Pipes", "product_keywords": "pipe, valve",
                          "user_ids": [(6, 0, (self.alice | self.bob).ids)], "team_id": self.team.id})
        leads = self._leads(*[indiamart_row(qid=str(i), mobile="90000000%02d" % i) for i in range(3)])
        self.assertEqual(leads.mapped("user_id").ids, [self.alice.id, self.bob.id])
        self.assertEqual([l.user_id for l in leads], [self.alice, self.bob, self.alice])
        self.assertEqual(set(leads.mapped("team_id").ids), {self.team.id})

    def test_first_matching_rule_wins_and_conditions(self):
        self.Rule.create({"name": "Gujarat", "sequence": 1, "states": "Gujarat", "user_ids": [(6, 0, self.bob.ids)]})
        self.Rule.create({"name": "Maharashtra", "sequence": 2, "states": "maharashtra",
                          "cities": "Pune, Mumbai", "user_ids": [(6, 0, self.alice.ids)]})
        self.Rule.create({"name": "TradeIndia only", "sequence": 0, "marketplace": "tradeindia",
                          "user_ids": [(6, 0, self.bob.ids)]})
        leads = self._leads(indiamart_row(qid="1"), indiamart_row(qid="2", SENDER_STATE="Gujarat"))
        self.assertEqual([l.user_id for l in leads], [self.alice, self.bob])

    def test_fallback_to_account_salesperson(self):
        self.Rule.create({"name": "Valves", "product_keywords": "valve", "user_ids": [(6, 0, self.alice.ids)]})
        leads = self._leads(indiamart_row())
        self.assertEqual(leads.user_id, self.carol)

    def test_account_filter(self):
        other = self.env["crm.marketplace.account"].create({"name": "Other", "marketplace": "indiamart",
                                                            "api_key": "X"})
        self.Rule.create({"name": "Other account only", "account_ids": [(6, 0, other.ids)],
                          "user_ids": [(6, 0, self.alice.ids)]})
        leads = self._leads(indiamart_row())
        self.assertEqual(leads.user_id, self.carol)

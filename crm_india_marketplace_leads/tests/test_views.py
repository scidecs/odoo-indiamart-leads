# -*- coding: utf-8 -*-
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestMarketplaceViews(TransactionCase):

    def test_settings_show_help_link(self):
        arch = self.env["res.config.settings"].get_views([(False, "form")])["views"]["form"]["arch"]
        self.assertIn("source=odoo-app-indiamart", arch)
        self.assertIn("Marketplace Accounts", arch)

    def test_account_form_shows_help_link(self):
        arch = self.env["crm.marketplace.account"].get_views([(False, "form")])["views"]["form"]["arch"]
        self.assertIn("source=odoo-app-indiamart", arch)
        self.assertIn("mailto:hello@scidecs.com", arch)

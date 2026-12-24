# -*- coding: utf-8 -*-
from datetime import datetime, timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import TransactionCase, tagged

from ..services.indiamart import ENDPOINT as INDIAMART_URL
from ..services.tradeindia import ENDPOINT as TRADEINDIA_URL
from .common import (INDIAMART_BAD_KEY, INDIAMART_NO_DATA, INDIAMART_TOO_FAST, fake_http, indiamart_ok,
                     indiamart_row, tradeindia_row)

NOW = datetime(2026, 12, 20, 6, 0, 0)


@tagged("post_install", "-at_install")
class TestMarketplaceSync(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True, mail_notrack=True))
        cls.company = cls.env.company
        cls.Account = cls.env["crm.marketplace.account"]
        # A database reused for manual testing may already hold accounts.
        cls.Account.search([]).write({"active": False})
        cls.tag = cls.env["crm.tag"].create({"name": "Marketplace test"})
        cls.indiamart = cls.Account.create({
            "name": "IndiaMART test",
            "marketplace": "indiamart",
            "api_key": "KEY123",
            "sync_from": NOW - timedelta(hours=6),
            "tag_ids": [(6, 0, cls.tag.ids)],
        })
        cls.tradeindia = cls.Account.create({
            "name": "TradeIndia test",
            "marketplace": "tradeindia",
            "api_key": "K1",
            "tradeindia_user_id": "U1",
            "tradeindia_profile_id": "P1",
            "sync_from": NOW - timedelta(hours=6),
        })

    def _pull(self, account, *responses, now=NOW, trigger="cron"):
        with patch.object(fields.Datetime, "now", return_value=now), fake_http(*responses) as calls:
            log = account._pull(trigger=trigger)
        return log, calls

    def test_pull_creates_lead_with_details(self):
        log, calls = self._pull(self.indiamart, indiamart_ok(indiamart_row()))
        self.assertEqual(len(calls), 1)
        self.assertEqual((log.state, log.fetched, log.created), ("success", 1, 1))
        lead = self.env["crm.lead"].search([("marketplace_enquiry_id", "=", "2405123456")])
        self.assertEqual(len(lead), 1)
        self.assertEqual(lead.marketplace, "indiamart")
        self.assertEqual(lead.marketplace_account_id, self.indiamart)
        self.assertEqual(lead.marketplace_product, "MS Pipes")
        self.assertEqual(lead.marketplace_quantity, "500 Kg")
        self.assertEqual(lead.contact_name, "Ramesh Kumar")
        self.assertEqual(lead.partner_name, "Kumar Traders")
        self.assertEqual(lead.email_from, "ramesh@example.com")
        self.assertEqual(lead.city, "Pune")
        self.assertEqual(lead.country_id.code, "IN")
        self.assertEqual(lead.state_id.name, "Maharashtra")
        self.assertEqual(lead.source_id.name, "IndiaMART")
        self.assertEqual(lead.marketplace_phone_key, "9876543210")
        self.assertIn(self.tag, lead.tag_ids)
        self.assertFalse(lead.user_id, "No rule and no default salesperson: the lead stays unassigned")
        self.assertIn("MS Pipes", lead.name)
        self.assertIn("construction", str(lead.description))
        self.assertEqual(self.indiamart.sync_from, NOW)
        self.assertEqual(self.indiamart.state, "ok")
        self.assertEqual(lead.marketplace_enquiry_count, 1)

    def test_same_enquiry_is_never_imported_twice(self):
        self._pull(self.indiamart, indiamart_ok(indiamart_row()))
        log, _calls = self._pull(self.indiamart, indiamart_ok(indiamart_row()), now=NOW + timedelta(minutes=20))
        self.assertEqual((log.created, log.duplicates), (0, 1))
        self.assertEqual(self.env["crm.lead"].search_count([("marketplace_enquiry_id", "=", "2405123456")]), 1)

    def test_second_pull_overlaps_previous_window(self):
        self._pull(self.indiamart, INDIAMART_NO_DATA)
        later = NOW + timedelta(minutes=20)
        log, _calls = self._pull(self.indiamart, INDIAMART_NO_DATA, now=later)
        self.assertEqual(log.state, "no_data")
        self.assertEqual(log.window_start, NOW - timedelta(minutes=5))
        self.assertEqual(log.window_end, later)

    def test_same_phone_is_merged_into_open_lead(self):
        self._pull(self.indiamart, indiamart_ok(indiamart_row()))
        # A different enquiry from the same buyer, written differently, on TradeIndia.
        log, _calls = self._pull(self.tradeindia, [tradeindia_row(mobile="098765 43210")])
        self.assertEqual((log.created, log.merged), (0, 1))
        lead = self.env["crm.lead"].search([("marketplace_phone_key", "=", "9876543210")])
        self.assertEqual(len(lead), 1)
        self.assertEqual(len(lead.marketplace_enquiry_ids), 2)
        self.assertTrue(any("Corrugated" in (m.body or "") for m in lead.message_ids))

    def test_phone_merge_respects_window_and_switch(self):
        self._pull(self.indiamart, indiamart_ok(indiamart_row()))
        self.tradeindia.phone_dedupe_days = 0
        log, _calls = self._pull(self.tradeindia, [tradeindia_row(mobile="9876543210")])
        self.assertEqual(log.created, 1)
        self.assertEqual(self.env["crm.lead"].search_count([("marketplace_phone_key", "=", "9876543210")]), 2)

    def test_phone_merge_ignores_old_leads(self):
        self._pull(self.indiamart, indiamart_ok(indiamart_row()))
        self.env.cr.execute("UPDATE crm_lead SET create_date = %s WHERE marketplace_phone_key = %s",
                            (NOW - timedelta(days=60), "9876543210"))
        self.env["crm.lead"].invalidate_model(["create_date"])
        log, _calls = self._pull(self.tradeindia, [tradeindia_row(mobile="9876543210")])
        self.assertEqual(log.created, 1)

    def test_bad_key_marks_account_and_keeps_window(self):
        before = self.indiamart.sync_from
        log, _calls = self._pull(self.indiamart, INDIAMART_BAD_KEY)
        self.assertEqual(log.state, "error")
        self.assertEqual(self.indiamart.state, "error")
        self.assertIn("401", self.indiamart.last_error)
        self.assertEqual(self.indiamart.sync_from, before)

    def test_rate_limit_is_logged_not_fatal(self):
        before = self.indiamart.sync_from
        log, _calls = self._pull(self.indiamart, INDIAMART_TOO_FAST)
        self.assertEqual(log.state, "rate_limited")
        self.assertNotEqual(self.indiamart.state, "error")
        self.assertEqual(self.indiamart.sync_from, before)

    def test_manual_pull_respects_five_minute_gap(self):
        self._pull(self.indiamart, INDIAMART_NO_DATA)
        with self.assertRaises(UserError), patch.object(fields.Datetime, "now",
                                                        return_value=NOW + timedelta(minutes=2)):
            self.indiamart.action_pull_now()

    def test_cron_only_pulls_due_accounts(self):
        self.tradeindia.active = False
        with patch.object(fields.Datetime, "now", return_value=NOW), fake_http(INDIAMART_NO_DATA) as calls:
            self.Account._cron_pull_all()
        self.assertEqual(len(calls), 1)
        # 10 minutes later: interval is 15, so nothing is called.
        with patch.object(fields.Datetime, "now", return_value=NOW + timedelta(minutes=10)), fake_http() as calls:
            self.Account._cron_pull_all()
        self.assertEqual(calls, [])
        with patch.object(fields.Datetime, "now", return_value=NOW + timedelta(minutes=16)), \
                fake_http(INDIAMART_NO_DATA) as calls:
            self.Account._cron_pull_all()
        self.assertEqual(len(calls), 1)

    def test_cron_survives_network_error(self):
        import requests
        with patch.object(fields.Datetime, "now", return_value=NOW), \
                fake_http(requests.ConnectionError("down"), [tradeindia_row()]) as calls:
            self.Account._cron_pull_all()
        self.assertEqual(len(calls), 2)
        self.assertEqual(self.indiamart.state, "retry")
        self.assertEqual(self.env["crm.lead"].search_count([("marketplace_enquiry_id", "=", "TI-778899")]), 1)

    def test_empty_fields_use_the_standard_address(self):
        self.assertFalse(self.indiamart.api_url or self.tradeindia.api_url)
        _log, calls = self._pull(self.indiamart, INDIAMART_NO_DATA)
        self.assertEqual((calls[0]["url"], calls[0]["params"]["glusr_crm_key"]), (INDIAMART_URL, "KEY123"))
        _log, calls = self._pull(self.tradeindia, [])
        self.assertEqual((calls[0]["url"], calls[0]["params"]["key"]), (TRADEINDIA_URL, "K1"))
        keyless = self.Account.create({"name": "No key", "marketplace": "indiamart",
                                       "sync_from": NOW - timedelta(hours=1)})
        log, calls = self._pull(keyless)
        self.assertEqual((calls, log.state, keyless.error_reason), ([], "error", "key_missing"))

    def test_key_never_reaches_errors_or_logs(self):
        import requests
        self.indiamart.api_key = "SECRET+KEY/99=="
        leak = "Max retries exceeded with url: /x?glusr_crm_key=SECRET%2BKEY%2F99%3D%3D"
        for answer in (requests.ConnectionError(leak), requests.Timeout(leak), requests.exceptions.SSLError(leak),
                       requests.exceptions.InvalidURL(leak),
                       {"CODE": 400, "MESSAGE": "Bad key SECRET+KEY/99== or SECRET%2BKEY%2F99%3D%3D"},
                       {"CODE": 429, "MESSAGE": "Slow down SECRET+KEY/99=="}):
            self.indiamart.last_call_at = False
            log, _calls = self._pull(self.indiamart, answer)
            for text in (log.message, log.summary, self.indiamart.last_error):
                self.assertTrue(text)
                self.assertNotIn("SECRET", text)

    def test_connection_problem_retries_then_needs_attention(self):
        import requests
        before = self.indiamart.sync_from
        for attempt in range(1, 5):
            log, _calls = self._pull(self.indiamart, requests.ConnectionError("down"),
                                     now=NOW + timedelta(minutes=20 * attempt))
            expected = "retry" if attempt < 4 else "error"
            self.assertEqual((self.indiamart.state, log.state), (expected, expected))
        self.assertEqual(self.indiamart.error_reason, "no_connection")
        self.assertEqual(self.indiamart.sync_from, before)
        self._pull(self.indiamart, INDIAMART_NO_DATA, now=NOW + timedelta(minutes=120))
        self.assertEqual((self.indiamart.state, self.indiamart.temporary_failures), ("ok", 0))
        self.assertFalse(self.indiamart.error_reason or self.indiamart.last_error)

    def test_refused_key_stays_visible_when_connection_drops(self):
        import requests
        self._pull(self.indiamart, INDIAMART_BAD_KEY)
        self._pull(self.indiamart, requests.ConnectionError("down"), now=NOW + timedelta(minutes=20))
        self.assertEqual((self.indiamart.state, self.indiamart.error_reason), ("error", "key_refused"))
        self.assertIn("401", self.indiamart.last_error)

    def test_backfill_moves_seven_days_per_run(self):
        self.indiamart.sync_from = NOW - timedelta(days=20)
        log, _calls = self._pull(self.indiamart, INDIAMART_NO_DATA)
        self.assertEqual(log.window_end, NOW - timedelta(days=13))
        self.assertEqual(self.indiamart.sync_from, NOW - timedelta(days=13))

    def test_failed_enquiry_is_kept_and_can_be_retried(self):
        original = type(self.indiamart)._prepare_lead_vals

        def broken(account, data):
            raise ValueError("boom")

        with patch.object(type(self.indiamart), "_prepare_lead_vals", broken):
            log, _calls = self._pull(self.indiamart, indiamart_ok(indiamart_row(), indiamart_row(qid="2", mobile="9000000002")))
        self.assertEqual((log.state, log.failed), ("partial", 2))
        self.assertEqual(self.indiamart.sync_from, NOW, "failures are kept aside, the window moves on")
        enquiries = self.env["crm.marketplace.enquiry"].search([("account_id", "=", self.indiamart.id)])
        self.assertEqual(set(enquiries.mapped("state")), {"failed"})
        self.assertIn("boom", enquiries[0].error)
        self.assertTrue(original)
        enquiries.action_retry()
        self.assertEqual(set(enquiries.mapped("state")), {"created"})
        self.assertEqual(len(enquiries.mapped("lead_id")), 2)

    def test_failed_enquiry_is_retried_by_next_pull(self):
        with patch.object(type(self.indiamart), "_prepare_lead_vals", side_effect=ValueError("boom"), autospec=True):
            self._pull(self.indiamart, indiamart_ok(indiamart_row()))
        log, _calls = self._pull(self.indiamart, indiamart_ok(indiamart_row()), now=NOW + timedelta(minutes=20))
        self.assertEqual(log.created, 1)

    def test_interval_minimum(self):
        with self.assertRaises(ValidationError):
            self.indiamart.interval_minutes = 2

    def test_keys_are_per_company(self):
        other = self.env["res.company"].create({"name": "Second Company"})
        account = self.Account.create({"name": "Other IM", "marketplace": "indiamart", "api_key": "OTHER",
                                       "company_id": other.id, "sync_from": NOW - timedelta(hours=1)})
        self._pull(self.indiamart, indiamart_ok(indiamart_row()))
        # The same enquiry ID reaching another company is a separate lead there.
        log, calls = self._pull(account, indiamart_ok(indiamart_row()))
        self.assertEqual(calls[0]["params"]["glusr_crm_key"], "OTHER")
        self.assertEqual(log.created, 1)
        lead = self.env["crm.lead"].search([("marketplace_account_id", "=", account.id)])
        self.assertEqual(lead.company_id, other)

    def test_prune_logs(self):
        log, _calls = self._pull(self.indiamart, INDIAMART_NO_DATA)
        self.env.cr.execute("UPDATE crm_marketplace_sync_log SET create_date = %s WHERE id = %s",
                            (NOW - timedelta(days=120), log.id))
        self.env["crm.marketplace.sync.log"].invalidate_model(["create_date"])
        self.Account._cron_prune_logs()
        self.assertFalse(log.exists())

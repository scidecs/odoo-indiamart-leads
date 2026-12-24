# -*- coding: utf-8 -*-
"""Remove API credentials that connection errors saved before 1.1.1."""

PATTERN = r"((?:glusr_crm_key|key|userid|profile_id)=)[^&\s)]+"


def migrate(cr, version):
    if not version:
        return
    for table, column in (("crm_marketplace_account", "last_error"), ("crm_marketplace_sync_log", "message")):
        cr.execute(
            "UPDATE %s SET %s = regexp_replace(%s, %%s, %%s, 'g') WHERE %s ~ %%s" % (table, column, column, column),
            (PATTERN, r"\1***", PATTERN))
    # Connection failures were stored as "Needs attention"; the next pull sets the state again.
    cr.execute("""UPDATE crm_marketplace_account SET state = 'retry', error_reason = 'no_connection'
                   WHERE state = 'error' AND last_error LIKE 'Could not reach %'""")

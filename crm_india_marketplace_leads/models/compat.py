# -*- coding: utf-8 -*-
"""Small shims so one code base installs on Odoo 18, 19 and 20."""
from odoo import models, release

ODOO_MAJOR = int(str(release.version_info[0]).split("~")[-1].split(".")[0])

# Odoo 19+ ignores ``_sql_constraints`` (it only logs a warning), so a model
# declaring constraints that way silently loses them. ``models.Constraint``
# does not exist on Odoo 18. Both forms yield the same PostgreSQL constraint
# name (``<table>_<key>``), so databases upgrade cleanly across versions.
HAS_CONSTRAINT = hasattr(models, "Constraint")


def sql_constraints(namespace, *specs):
    """Declare ``(key, definition, message)`` constraints in a model body."""
    if HAS_CONSTRAINT:
        for key, definition, message in specs:
            namespace["_%s" % key] = models.Constraint(definition, message)
    else:
        namespace["_sql_constraints"] = [tuple(spec) for spec in specs]


def lead_phone_fields(env):
    """Phone fields on crm.lead: ``mobile`` was removed in Odoo 19."""
    return [name for name in ("phone", "mobile") if name in env["crm.lead"]._fields]

# -*- coding: utf-8 -*-
{
    "name": "IndiaMART Leads to CRM",
    "summary": "Free IndiaMART and TradeIndia lead integration for Odoo CRM: scheduled pull of buyer enquiries, "
               "dedupe by enquiry ID and phone, salesperson assignment rules and a sync log",
    "description": """
IndiaMART and TradeIndia leads in Odoo CRM
==========================================
Pull B2B buyer enquiries from the IndiaMART Lead Manager Pull API and the TradeIndia
My Inquiry API into Odoo CRM as leads, on a schedule. Each lead keeps the product,
quantity, buyer details, enquiry ID and marketplace. Duplicates are caught by enquiry ID
and by phone number, leads are assigned to salespeople by rules (marketplace, product
keyword, state or city, round-robin) and every pull is written to a sync log.

API keys are entered per company. Works on Odoo 18, 19 and 20, Community and Enterprise.
""",
    "version": "18.0.1.1.0",
    "category": "Sales/CRM",
    "author": "Scidecs",
    "maintainer": "Scidecs",
    "website": "https://www.scidecs.com/contact?source=odoo-store-indiamart",
    "support": "hello@scidecs.com",
    "license": "LGPL-3",
    "depends": ["crm", "utm"],
    "external_dependencies": {"python": ["requests"]},
    "data": [
        "security/ir.model.access.csv",
        "security/ir_rule_data.xml",
        "data/ir_cron_data.xml",
        "views/marketplace_account_views.xml",
        "views/marketplace_rule_views.xml",
        "views/marketplace_sync_log_views.xml",
        "views/marketplace_enquiry_views.xml",
        "views/crm_lead_views.xml",
        "views/res_config_settings_views.xml",
        "views/menus.xml",
        "data/scidecs_usage_data.xml",
    ],
    "images": ["static/description/banner.png"],
    "application": False,
    "installable": True,
    "auto_install": False,
}

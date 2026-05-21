# -*- coding: utf-8 -*-
{
    'name': "Odoo shopee",

    'summary': "",

    'description': """""",

    'author': "My Company",
    'website': "https://www.yourcompany.com",

    # Categories can be used to filter modules in modules listing
    # Check https://github.com/odoo/odoo/blob/15.0/odoo/addons/base/data/ir_module_category_data.xml
    # for the full list
    'category': 'Uncategorized',
    'version': '0.1',

    # any module necessary for this one to work correctly
    'depends': ['purchase_stock', 'advanced_marketplace_integration'],

    # always loaded
    'data': [
        'security/ir.model.access.csv',
        'data/cron_api.xml',
        'data/shopee_config_data.xml',
        # 'data/akeneo_product_channel_data.xml',
        'data/res_partner_data.xml',
        'data/product_data.xml',

        'views/res_config_settings_views_inherit.xml',
        'views/sale_order_view_inherit.xml',
        'views/product_views.xml',
        'views/stock_picking_view_inherit.xml',
        'views/marketplace_product_mapping_views.xml',
        'views/shopee_config_views.xml',
        'views/marketplace_api_log_views.xml',
        'views/shopee_webhook_queue_views.xml',
        'views/shopee_category_views.xml',
        'wizard/shopee_config_wizard_views.xml',
    ],

}

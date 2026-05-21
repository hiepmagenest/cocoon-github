# -*- coding: utf-8 -*-
{
    'name': "Odoo tiktok",

    'summary': "",

    'description': """""",

    'author': "My Company",
    'website': "https://www.yourcompany.com",

    'category': 'Uncategorized',
    'version': '0.1',

    # any module necessary for this one to work correctly
    'depends': ['purchase_stock', 'advanced_marketplace_integration'],

    # always loaded
    'data': [
        'security/ir.model.access.csv',

        'data/tiktok_config_data.xml',
        'data/res_partner_data.xml',
        'data/cron_job.xml',
        'data/product_data.xml',
        #views
        'views/tiktok_config_views.xml',
        'views/tiktok_webhook_queue_views.xml',
        'views/marketplace_api_log_views.xml',
        # 'views/res_config_settings_views.xml',
        'views/stock_picking_views.xml',
        'views/sale_order_views.xml',
        'views/product_views.xml',
        'views/marketplace_product_mapping_views.xml',
        'views/tiktok_category_views.xml',

        #wizard
        'wizard/tiktok_webhook_config_views.xml',
        'wizard/get_order_details_views.xml',
    ],

}

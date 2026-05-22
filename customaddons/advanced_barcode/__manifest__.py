{
    'name': 'Advanced Barcode',
    'version': '19.0.1.0.0',
    'category': 'Sales/Sales',
    'summary': 'Scan a barcode to look up sale orders by tracking number or reference.',
    'description': """
Advanced Barcode
================

Adds a top-level menu where the user can scan a barcode (with a physical scanner
or by typing) and instantly see the matching sale order's status and details.

The order is resolved by:
  1. exact match on ``sale.order.tracking_number`` (from advanced_marketplace_integration module);
  2. fallback to exact match on ``sale.order.name`` (order reference).
""",
    'depends': [
        'sale_management',
        'barcodes',
        'advanced_marketplace_integration'
    ],
    'data': [
        'security/ir.model.access.csv',
        'views/sale_order_status_scanner_views.xml',
        'views/menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'advanced_barcode/static/src/mobile_barcode_field.js',
            'advanced_barcode/static/src/mobile_barcode_field.xml',
        ],
    },
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}
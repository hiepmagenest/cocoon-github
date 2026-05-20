from odoo import fields, models


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    tracking_number = fields.Char(
        string='Tracking Number',
        copy=False,
        index=True,
        help='External tracking identifier used by the Advanced Barcode scanner '
             'to look up this order.',
    )
    marketplace_status = fields.Char(
        string='Marketplace Status',
        copy=False,
        index=True,
        tracking=True,
        help='Raw order status synced from the external marketplace / sales channel. '
             'Free text because each marketplace (Shopee, Lazada, Tiki, ...) uses its own vocabulary.',
    )
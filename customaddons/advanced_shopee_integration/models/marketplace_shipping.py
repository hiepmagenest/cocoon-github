from odoo import fields, models


class MarketplaceShipping(models.Model):
    _inherit = 'marketplace.shipping'

    shopee_logistics_channel_id = fields.Char(
        string='Shopee Logistics Channel ID'
    )
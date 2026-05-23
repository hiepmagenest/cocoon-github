from odoo import fields, models

class MarketplaceShipping(models.Model):
    _inherit = 'marketplace.shipping'

    tiktok_shipping_provider_id = fields.Char(
        string='TikTok Shipping Provider ID'
    )
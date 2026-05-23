from odoo import fields, models

class MarketplaceShipping(models.Model):
    _name = 'marketplace.shipping'
    _description = 'Marketplace Shipping'

    name = fields.Char(
        required=True
    )
    code = fields.Char()
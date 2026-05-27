import random
import datetime
from odoo import models, fields, api, _


class CocoonBatchOrderLine(models.Model):
    _name = 'cocoon.batch.order.line'

    batch_order_id = fields.Many2one('cocoon.batch.order', ondelete='cascade')
    product_id = fields.Many2one('product.product', string='Product')
    sku = fields.Char(string='SKU', related='product_id.default_code')
    barcode = fields.Char(string='Barcode', related='product_id.barcode')
    product_uom_qty = fields.Float(string='Quantity')
    product_uom = fields.Char(string='Unit of Measure')


# -*- coding: utf-8 -*-
from odoo import fields, models


class CocoonBasket(models.Model):
    _name = 'cocoon.basket'
    _description = 'Giỏ hàng Pick/Pack'
    _rec_name = 'name'

    name = fields.Char('Mã giỏ', required=True, copy=False)
    barcode = fields.Char('Barcode', required=True, copy=False, index=True)
    state = fields.Selection([
        ('available', 'Sẵn sàng'),
        ('in_pick', 'Đang Pick'),
        ('in_pack', 'Đang Pack'),
    ], string='Trạng thái', default='available', tracking=True)
    pick_batch_id = fields.Many2one('stock.picking.batch', 'Batch Pick', readonly=True)
    pack_batch_id = fields.Many2one('stock.picking.batch', 'Batch Pack', readonly=True)
    basket_line_ids = fields.One2many('cocoon.basket.line', 'basket_id', 'Sản phẩm trong giỏ')

    _sql_constraints = [
        ('barcode_unique', 'UNIQUE(barcode)', 'Barcode giỏ phải là duy nhất.'),
    ]

    def action_reset(self):
        """Giải phóng giỏ về trạng thái sẵn sàng."""
        self.write({
            'state': 'available',
            'pick_batch_id': False,
            'pack_batch_id': False,
        })
        self.basket_line_ids.unlink()


class CocoonBasketLine(models.Model):
    _name = 'cocoon.basket.line'
    _description = 'Sản phẩm trong giỏ'

    basket_id = fields.Many2one('cocoon.basket', required=True, ondelete='cascade')
    product_id = fields.Many2one('product.product', 'Sản phẩm', required=True)
    qty_done = fields.Float('SL đã pick', default=0)

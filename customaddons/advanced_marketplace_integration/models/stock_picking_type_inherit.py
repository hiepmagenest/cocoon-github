# -*- coding: utf-8 -*-
from odoo import fields, models


class StockPickingTypeInherit(models.Model):
    _inherit = 'stock.picking.type'

    require_basket_scan = fields.Boolean(
        string='Yêu cầu quét giỏ hàng',
        help='Khi bật, màn hình scan barcode sẽ bắt buộc scan barcode giỏ hàng '
             'trước khi cho phép scan sản phẩm.',
    )

    def _get_barcode_config(self):
        config = super()._get_barcode_config()
        config['require_basket_scan'] = self.require_basket_scan
        return config

# -*- coding: utf-8 -*-
from odoo import http, _
from odoo.http import request
from odoo.addons.stock_barcode_picking_batch.controllers.main import StockBarcodePickingBatchController


class CocoonStockBarcodeController(StockBarcodePickingBatchController):

    @http.route()
    def main_menu(self, barcode):
        result = self._try_open_basket_pack(barcode)
        if result:
            return result
        return super().main_menu(barcode)

    def _try_open_basket_pack(self, barcode):
        basket = request.env['cocoon.basket'].search([('barcode', '=', barcode)], limit=1)
        if not basket:
            return False
        if basket.state != 'in_pack':
            state_label = dict(basket._fields['state'].selection).get(basket.state, basket.state)
            return {
                'warning': _('Giỏ "%(name)s" đang ở trạng thái "%(state)s", không thể mở view pack.', name=basket.name, state=state_label)
            }
        if not basket.pack_batch_id:
            return {'warning': _('Giỏ "%(name)s" không có batch pack.', name=basket.name)}
        batch = basket.pack_batch_id
        if batch.state in ('done', 'cancel'):
            state_label = dict(batch._fields['state'].selection).get(batch.state, batch.state)
            return {
                'warning': _('Batch pack của giỏ "%(name)s" đã %(state)s.', name=basket.name, state=state_label)
            }
        action = batch.action_client_action()
        return {'action': action}

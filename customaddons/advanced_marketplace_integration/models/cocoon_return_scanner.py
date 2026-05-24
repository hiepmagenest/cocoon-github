# -*- coding: utf-8 -*-
import logging

from odoo import api, fields, models, _

_logger = logging.getLogger(__name__)

_PLATFORM_CONNECTOR_MODEL = {
    'tiktok': 'tiktok.config',
    'shopee': 'shopee.config',
}


class CocoonReturnScanner(models.TransientModel):
    _name = 'cocoon.return.scanner'
    _description = 'Return Package Scanner'
    _inherit = ['barcodes.barcode_events_mixin']
    _rec_name = 'last_barcode'

    batch_id = fields.Many2one(
        comodel_name='cocoon.batch.order',
        string='Batch Order',
        required=True, 
        readonly=True
    )
    last_barcode = fields.Char(string='Mã gói đã quét', readonly=True)
    message = fields.Char(string='Thông báo', readonly=True)
    message_type = fields.Selection(
        selection=[
            ('success', 'Thành công'),
            ('warning', 'Cảnh báo'),
            ('danger', 'Lỗi'),
        ],
        readonly=True
    )
    manual_barcode = fields.Char(string='Nhập mã gói hoàn')
    sale_order_id = fields.Many2one(
        comodel_name='sale.order',
        string='Đơn hàng tìm được',
        readonly=True
    )
    return_picking_ids = fields.Many2many(
        comodel_name='stock.picking',
        relation='cocoon_return_scanner_picking_rel',
        column1='scanner_id',
        column2='picking_id',
        string='Phiếu hoàn đã tạo',
        readonly=True,
    )

    def action_process_manual(self):
        self.ensure_one()
        barcode = (self.manual_barcode or '').strip()
        if not barcode:
            return
        self.manual_barcode = False
        self.on_barcode_scanned(barcode)

    def on_barcode_scanned(self, barcode):
        self.ensure_one()
        barcode = (barcode or '').strip()
        if not barcode:
            return
        self.last_barcode = barcode
        self.message = False
        self.message_type = False

        if not self.batch_id.marketplace_channel_id:
            self.message = _('Batch chưa chọn sàn (marketplace_channel_id). Vui lòng cập nhật trước khi quét.')
            self.message_type = 'warning'
            return

        order = self._find_sale_order_from_return_package(barcode)
        if not order:
            if not self.message:
                self.message = _('Không tìm thấy đơn hàng cho mã gói: %s') % barcode
                self.message_type = 'danger'
            self.sale_order_id = False
            return

        batch_shipping = self.batch_id.marketplace_shipping_id
        order_shipping = order.marketplace_shipping_id
        if batch_shipping and order_shipping and batch_shipping != order_shipping:
            self.message = _(
                'Đơn %s thuộc đơn vị vận chuyển "%s", không khớp với batch ("%s"). Vui lòng kiểm tra lại.'
            ) % (order.name, order_shipping.name, batch_shipping.name)
            self.message_type = 'warning'
            self.sale_order_id = order.id
            return

        done_pickings = order.picking_ids.filtered(
            lambda p: p.state == 'done' and p.picking_type_code == 'outgoing'
        )
        if not done_pickings:
            self.message = _('Đơn %s không có phiếu giao hàng đã hoàn thành') % order.name
            self.message_type = 'warning'
            self.sale_order_id = order.id
            return

        new_pickings = self._create_return_pickings(done_pickings)

        if self.batch_id:
            self.batch_id.write({
                'order_ids': [(4, order.id)],
                'return_picking_ids': [(4, p.id) for p in new_pickings],
            })

        self.sale_order_id = order.id
        self.return_picking_ids = [(6, 0, new_pickings.ids)]
        self.message = _('Đã tạo %d phiếu hoàn hàng cho đơn %s') % (len(new_pickings), order.name)
        self.message_type = 'success'

    def _find_sale_order_from_return_package(self, return_package_id):
        platform = self.batch_id.marketplace_channel_id.platform
        if not platform:
            _logger.warning('cocoon.return.scanner: batch %s has no marketplace_channel_id set', self.batch_id.name)
            return self.env['sale.order']

        model_name = _PLATFORM_CONNECTOR_MODEL.get(platform)
        if not model_name or model_name not in self.env:
            _logger.warning('cocoon.return.scanner: no connector model for platform %s', platform)
            return self.env['sale.order']

        connector = self.env[model_name].sudo().search([('state', '=', 'connected')], limit=1)
        if not connector or not hasattr(connector, 'get_return_order'):
            return self.env['sale.order']

        result = connector.get_return_order(return_package_id)
        if not result:
            return self.env['sale.order']

        return_orders = result.get('return_orders', [])

        if not return_orders:
            self.message = _('API %s không trả về thông tin hoàn hàng cho mã: %s') % (platform, return_package_id)
            self.message_type = 'danger'
            return self.env['sale.order']

        order_id = return_orders[0].get('order_id')
        if not order_id:
            self.message = _('Dữ liệu hoàn hàng từ %s không có order_id (mã: %s)') % (platform, return_package_id)
            self.message_type = 'danger'
            return self.env['sale.order']

        return self.env['sale.order'].sudo().search([('name', '=', order_id)], limit=1)

    def _create_return_pickings(self, pickings):
        new_pickings = self.env['stock.picking']
        for picking in pickings:
            existing_returns = picking.return_ids.filtered(lambda r: r.state != 'cancel')
            if existing_returns:
                new_pickings |= existing_returns
                continue
            product_return_moves = [(0, 0, {
                'product_id': move.product_id.id,
                'quantity': move.quantity,
                'move_id': move.id,
            }) for move in picking.move_ids]
            if not product_return_moves:
                continue
            return_wizard = self.env['stock.return.picking'].sudo().create({
                'picking_id': picking.id,
                'product_return_moves': product_return_moves,
            })
            new_picking = return_wizard._create_return()
            if new_picking:
                new_pickings |= new_picking
        return new_pickings
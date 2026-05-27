# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class StockPickingBatchInherit(models.Model):
    _inherit = 'stock.picking.batch'

    basket_id = fields.Many2one('cocoon.basket', string='Giỏ hàng', readonly=True)

    @api.constrains('basket_id')
    def _check_basket_availability(self):
        """Chỉ cho phép gán giỏ khi giỏ đang sẵn sàng,
        hoặc khi giỏ đã được chỉ định cho chính batch này (pick/pack).
        """
        if self.env.context.get('skip_basket_availability_check'):
            return
        for batch in self:
            basket = batch.basket_id
            if not basket:
                continue
            # Giỏ đang sẵn sàng → luôn OK
            if basket.state == 'available':
                continue
            # Giỏ đã gắn với chính batch này → OK (pick hoặc pack)
            if basket.pick_batch_id == batch or basket.pack_batch_id == batch:
                continue
            raise ValidationError(
                _('Giỏ "%s" đang bận (trạng thái: %s), không thể gán vào batch này.')
                % (basket.name, dict(basket._fields['state'].selection).get(basket.state, basket.state))
            )

    @api.model
    def _get_fields_stock_barcode(self):
        """Thêm basket_id vào data payload gửi lên stock_barcode frontend."""
        fields_list = super()._get_fields_stock_barcode()
        return fields_list + ['basket_id']

    def barcode_scan_basket(self, barcode):
        """Gán giỏ hàng vào batch qua barcode.
        Được gọi từ JS khi scan barcode mà batch chưa có giỏ.
        """
        self.ensure_one()
        basket = self.env['cocoon.basket'].search([('barcode', '=', barcode)], limit=1)
        if not basket:
            return {'success': False, 'warning': _('Không tìm thấy giỏ: %s') % barcode}
        if self.basket_id:
            return {'success': False, 'warning': _('Batch đã có giỏ: %s') % self.basket_id.name}
        if basket.state != 'available':
            return {
                'success': False,
                'warning': _('Giỏ %s đang bận (%s).') % (basket.name, basket.state),
            }
        self.write({'basket_id': basket.id})
        basket.write({'state': 'in_pick', 'pick_batch_id': self.id})
        return {'success': True, 'basket_id': basket.id, 'basket_name': basket.name}

    def barcode_sync_basket_lines(self):
        """Đồng bộ cocoon.basket.line từ qty_done hiện tại của move lines.
        Được gọi từ JS sau mỗi lần save() để giữ basket lines luôn chính xác.
        """
        self.ensure_one()
        if not self.basket_id:
            return
        # Tổng hợp qty đã done theo product
        product_qty = {}
        for ml in self.move_line_ids.filtered(lambda l: l.state not in ('done', 'cancel')):
            if ml.quantity > 0:
                pid = ml.product_id.id
                product_qty[pid] = product_qty.get(pid, 0) + ml.quantity

        # Sync: cập nhật existing, tạo mới, xoá dư
        existing = {line.product_id.id: line for line in self.basket_id.basket_line_ids}
        for product_id, qty in product_qty.items():
            if product_id in existing:
                existing[product_id].qty_done = qty
            else:
                self.env['cocoon.basket.line'].create({
                    'basket_id': self.basket_id.id,
                    'product_id': product_id,
                    'qty_done': qty,
                })
        for product_id, line in existing.items():
            if product_id not in product_qty:
                line.unlink()

    def action_done(self):
        # Validate Pack batch: chỉ được pack sản phẩm có trong giỏ
        for batch in self:
            if not batch.basket_id or batch.basket_id.pack_batch_id != batch:
                continue
            basket_products = batch.basket_id.basket_line_ids.mapped('product_id')
            invalid = batch.move_line_ids.filtered(
                lambda ml: ml.quantity > 0 and ml.product_id not in basket_products
            )
            if invalid:
                names = ', '.join(invalid.mapped('product_id.display_name'))
                raise UserError(_(f'Sản phẩm không có trong giỏ hàng: {names}'))

        res = super().action_done()

        for batch in self:
            if not batch.basket_id:
                continue
            if batch.basket_id.pick_batch_id == batch:
                batch._create_pack_batch()
            elif batch.basket_id.pack_batch_id == batch:
                batch.basket_id.write({
                    'state': 'available',
                    'pick_batch_id': False,
                    'pack_batch_id': False,
                })
                batch.basket_id.basket_line_ids.unlink()

        return res

    def _create_pack_batch(self):
        self.ensure_one()
        basket = self.basket_id
        sale_orders = self.picking_ids.mapped('sale_id')
        if not sale_orders or not self.picking_ids:
            return

        warehouse = self.picking_ids[0].picking_type_id.warehouse_id
        pack_type_ids = warehouse.pack_type_id.ids

        pack_pickings = sale_orders.mapped('picking_ids').filtered(
            lambda p: p.picking_type_id.id in pack_type_ids
                   and p.state not in ('done', 'cancel')
        )
        if not pack_pickings:
            return

        # Bypass constraint: giỏ đang in_pick → hợp lệ khi hệ thống tạo pack batch
        pack_batch = self.env['stock.picking.batch'].with_context(
            skip_basket_availability_check=True
        ).create({
            'picking_ids': [(6, 0, pack_pickings.ids)],
            'basket_id': basket.id,
            'user_id': self.env.uid,
        })
        basket.write({
            'state': 'in_pack',
            'pack_batch_id': pack_batch.id,
        })

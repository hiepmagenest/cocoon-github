# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class CocoonBatchOrderWizard(models.TransientModel):
    _name = 'cocoon.batch.order.wizard'
    _description = 'Tạo Batch Order'

    order_ids = fields.Many2many('sale.order', string='Đơn hàng đã chọn')
    order_count = fields.Integer(string='Số đơn', compute='_compute_order_count')
    order_type = fields.Selection(
        selection=[
            ("shipping", "Giao hàng"),
            ("return", "Hoàn hàng")
        ],
        required=True,
        default='shipping'
    )
    coordinator_id = fields.Many2one(
        'res.users',
        string='Nhân viên điều phối',
        default=lambda self: self.env.user,
    )

    @api.depends('order_ids')
    def _compute_order_count(self):
        for rec in self:
            rec.order_count = len(rec.order_ids)

    @api.model
    def action_open_wizard_for_orders(self, orders):
        if not orders:
            raise UserError(_('Vui lòng chọn ít nhất một đơn hàng.'))
        if len(orders) > 600:
            raise UserError(_('Vui lòng gom tối đa 600 đơn hàng.'))
        self._validate_orders(orders)
        wizard = self.create({
            'order_ids': [(6, 0, orders.ids)],
            'order_type': 'shipping'
        })
        return {
            'type': 'ir.actions.act_window',
            'name': _('In Shipping label'),
            'res_model': 'cocoon.batch.order.wizard',
            'res_id': wizard.id,
            'view_mode': 'form',
            'target': 'new'
        }

    def _validate_orders(self, orders=None):
        """Raise UserError nếu có đơn hàng không hợp lệ."""
        # Đơn đã bị hủy
        cancelled = orders.filtered(lambda o: o.state == 'cancel')
        if cancelled:
            raise UserError(_(
                'Các đơn hàng sau đã bị hủy, không thể thêm vào batch:\n%s'
            ) % ', '.join(cancelled.mapped('name')))

        # Đơn đã thuộc batch đang hoạt động (draft / processing / ready)
        active_batches = self.env['cocoon.batch.shipping.label'].search([
            ('order_ids', 'in', orders.ids),
            ('state', 'in', ['draft', 'processing', 'ready']),
        ])
        if active_batches:
            already_in = active_batches.mapped('order_ids') & orders
            raise UserError(_(
                'Các đơn hàng sau đã thuộc một phiếu in đang hoạt động:\n%s'
            ) % ', '.join(already_in.mapped('name')))

        dup_values = set(
            v for v in orders.mapped('duplicate_order') if v
        )
        if len(dup_values) > 1:
            raise UserError(_(
                'Các đơn hàng không cùng nhóm đơn trùng (sản phẩm/kênh/vận chuyển khác nhau).\n'
                'Vui lòng chọn lại các đơn có cùng sản phẩm, kênh và đơn vị vận chuyển.'
            ))
        if not dup_values:
            raise UserError(_(
                'Các đơn hàng chưa có thông tin đơn trùng. '
                'Hãy đảm bảo đơn đã có kênh và đơn vị vận chuyển.'
            ))

    def action_confirm(self):
        self.ensure_one()
        if not self.order_ids:
            raise UserError(_('Không có đơn hàng nào được chọn.'))
        batch = self.env['cocoon.batch.shipping.label'].create({
            'order_ids': [(6, 0, self.order_ids.ids)],
            'channel_id': self.order_ids[0].channel_id.id if self.order_ids[0].channel_id else False,
            'marketplace_shipping_id': self.order_ids[0].marketplace_shipping_id.id if self.order_ids[
                0].marketplace_shipping_id else False
        })
        batch.write({'state': 'processing'})
        batch._start_background_processing()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Batch Order'),
            'res_model': 'cocoon.batch.shipping.label',
            'res_id': batch.id,
            'view_mode': 'form',
            'target': 'current',
        }

# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class CocoonBatchOrderWizard(models.TransientModel):
    _name = 'cocoon.batch.order.wizard'
    _description = 'Tạo Batch Order'

    order_ids = fields.Many2many('sale.order', string='Đơn hàng đã chọn')
    order_count = fields.Integer(string='Số đơn', compute='_compute_order_count')
    batch_type = fields.Selection(
        selection=[('same', 'Đơn trùng'), ('mixed', 'Đơn mixed')],
        string='Loại batch',
        required=True,
        default='same',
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
        wizard = self.create({
            'order_ids': [(6, 0, orders.ids)],
            'coordinator_id': self.env.uid,
            'order_type': 'shipping'
        })
        return {
            'type': 'ir.actions.act_window',
            'name': _('Tạo Batch Order'),
            'res_model': 'cocoon.batch.order.wizard',
            'res_id': wizard.id,
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_batch_type': 'same'
            }
        }

    def _validate_orders(self):
        """Raise UserError nếu có đơn hàng không hợp lệ."""
        # Đơn đã bị hủy
        cancelled = self.order_ids.filtered(lambda o: o.state == 'cancel')
        if cancelled:
            raise UserError(_(
                'Các đơn hàng sau đã bị hủy, không thể thêm vào batch:\n%s'
            ) % ', '.join(cancelled.mapped('name')))

        # Đơn đã thuộc batch đang hoạt động (draft / processing / ready)
        active_batches = self.env['cocoon.batch.order'].search([
            ('order_ids', 'in', self.order_ids.ids),
            ('state', 'in', ['draft', 'processing', 'ready']),
        ])
        if active_batches:
            already_in = active_batches.mapped('order_ids') & self.order_ids
            raise UserError(_(
                'Các đơn hàng sau đã thuộc một batch đang hoạt động:\n%s'
            ) % ', '.join(already_in.mapped('name')))

    def action_confirm(self):
        self.ensure_one()
        if not self.order_ids:
            raise UserError(_('Không có đơn hàng nào được chọn.'))
        self._validate_orders()
        batch = self.env['cocoon.batch.order'].create({
            'batch_type': self.batch_type,
            'order_ids': [(6, 0, self.order_ids.ids)],
            'coordinator_id': self.coordinator_id.id,
        })
        if self.batch_type == 'same':
            batch.write({'state': 'processing'})
            self.env.cr.commit()
            batch._start_background_processing()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Batch Order'),
            'res_model': 'cocoon.batch.order',
            'res_id': batch.id,
            'view_mode': 'form',
            'target': 'current',
        }

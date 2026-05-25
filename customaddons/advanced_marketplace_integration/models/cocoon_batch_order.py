# -*- coding: utf-8 -*-
import base64
import io
import logging
import threading
import traceback

from odoo import api, fields, models, _
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

# model name → module xmlid ref for its singleton connector record
_PLATFORM_CONNECTOR_MODEL = {
    'shopee': 'shopee.config',
    'tiktok': 'tiktok.config',
}


class CocoonBatchOrder(models.Model):
    _name = 'cocoon.batch.order'
    _description = 'Cocoon Batch Order'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'create_date desc'

    name = fields.Char(
        string='Mã batch',
        required=True,
        readonly=True,
        copy=False,
        default=lambda self: _('New'),
    )
    batch_type = fields.Selection(
        selection=[('same', 'Đơn trùng'), ('mixed', 'Đơn mixed')],
        string='Loại batch',
        required=True,
        tracking=True,
    )
    order_ids = fields.One2many(
        'sale.order',
        'batch_order_id',
        string='Đơn hàng',
    )
    order_count = fields.Integer(string='Số đơn', compute='_compute_order_count')
    coordinator_id = fields.Many2one('res.users', string='Nhân viên điều phối', tracking=True)
    state = fields.Selection(
        selection=[
            ('draft', 'Nháp'),
            ('processing', 'Đang xử lý'),
            ('ready', 'Sẵn sàng'),
            ('failed', 'Thất bại'),
        ],
        string='Trạng thái',
        default='draft',
        tracking=True,
    )
    label_file = fields.Binary(string='File nhãn (PDF)', attachment=True)
    label_filename = fields.Char()
    label_log = fields.Text(string='Log xử lý', readonly=True)
    channel_id = fields.Many2one(
        'marketplace.channel',
        string='Channel'
    )
    marketplace_shipping_id = fields.Many2one(
        'marketplace.shipping',
        string='Đơn vị vận chuyển'
    )
    label_error_ids = fields.One2many(
        'cocoon.batch.label.error',
        'batch_id',
        string='Đơn lỗi nhãn',
        readonly=True,
    )
    picking_batch_id = fields.Many2one('stock.picking.batch', string='Batch Picking', readonly=True)

    @api.depends('order_ids')
    def _compute_order_count(self):
        for rec in self:
            rec.order_count = len(rec.order_ids)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('cocoon.batch.order') or _('New')
        return super().create(vals_list)

    def action_view_orders(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Đơn hàng trong batch'),
            'res_model': 'sale.order',
            'view_mode': 'list,form',
            'domain': [('id', 'in', self.order_ids.ids)],
        }

    def action_view_batch_picking(self):
        self.ensure_one()
        if not self.picking_batch_id:
            raise UserError(_('Chưa tạo Batch Picking cho batch này.'))
        return {
            'type': 'ir.actions.act_window',
            'name': _('Batch Picking'),
            'res_model': 'stock.picking.batch',
            'view_mode': 'form',
            'res_id': self.picking_batch_id.id,
        }


    def _create_batch_picking(self, log_lines):
        picking_ids = []
        for order in self.order_ids:
            pending = order.picking_ids.filtered(lambda p: p.state not in ('done', 'cancel'))
            picking_ids.extend(pending.ids)
        if not picking_ids:
            log_lines.append('[WARN] Không có phiếu kho nào để tạo Batch Picking.')
            return
        try:
            batch = self.env['stock.picking.batch'].create({
                'name': self.name,
                'picking_ids': [(6, 0, picking_ids)],
                'user_id': self.coordinator_id.id or self.env.uid,
            })
            self.picking_batch_id = batch.id
            log_lines.append(f'[OK] Đã tạo Batch Picking: {batch.name}')
        except Exception as e:
            log_lines.append(f'[FAIL] Tạo Batch Picking thất bại: {e}')
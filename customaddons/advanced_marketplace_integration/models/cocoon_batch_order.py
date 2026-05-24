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
        selection=[('same', 'Đơn trùng'), ('mixed', 'Đơn mixed'), ('none', 'Không có')],
        string='Loại batch',
        required=True,
        tracking=True,
    )
    order_ids = fields.Many2many(
        'sale.order',
        'cocoon_batch_order_sale_order_rel',
        'batch_id',
        'order_id',
        string='Đơn hàng',
    )
    order_type = fields.Selection(
        selection=[
            ("shipping", "Giao hàng"),
            ("return", "Hoàn hàng")
        ],
        string="Loại",
        default="shipping",
        tracking=True,
        required=True,
        help="Loại đơn hàng trong biên bản bàn giao"
    )
    marketplace_channel_id = fields.Many2one(
        comodel_name='marketplace.channel',
        string='Sàn'
    )
    marketplace_shipping_id = fields.Many2one(
        comodel_name='marketplace.shipping',
        string='Đơn vị vận chuyển'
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
    picking_batch_id = fields.Many2one('stock.picking.batch', string='Batch Picking', readonly=True)
    return_picking_ids = fields.Many2many(
        comodel_name='stock.picking',
        relation='cocoon_batch_return_picking_rel',
        column1='batch_id',
        column2='picking_id',
        string='Phiếu hoàn hàng',
    )
    return_picking_count = fields.Integer(string='Số phiếu hoàn', compute='_compute_return_picking_count')

    @api.depends('order_ids')
    def _compute_order_count(self):
        for rec in self:
            rec.order_count = len(rec.order_ids)

    @api.depends('return_picking_ids')
    def _compute_return_picking_count(self):
        for rec in self:
            rec.return_picking_count = len(rec.return_picking_ids)

    @api.onchange('order_type')
    def _onchange_order_type(self):
        if self.order_type == "shipping":
            self.batch_type = "same"
        elif self.order_type == "return":
            self.batch_type = "none"

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('cocoon.batch.order') if vals.get("order_type") == "shipping" else self.env['ir.sequence'].next_by_code('cocoon.batch.return.order') or _('New')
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

    def action_view_return_pickings(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Phiếu hoàn hàng'),
            'res_model': 'stock.picking',
            'view_mode': 'list,form',
            'domain': [('id', 'in', self.return_picking_ids.ids)],
        }

    def action_open_return_scanner(self):
        self.ensure_one()
        scanner = self.env['cocoon.return.scanner'].create({'batch_id': self.id})
        return {
            'type': 'ir.actions.act_window',
            'name': _('Quét gói hoàn hàng'),
            'res_model': 'cocoon.return.scanner',
            'res_id': scanner.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_print_batch_order(self):
        self.ensure_one()
        # Print code

    def action_process(self):
        """Trigger background processing. Called from button or wizard."""
        for rec in self:
            if rec.state not in ('draft', 'failed'):
                raise UserError(_('Chỉ có thể xử lý batch ở trạng thái Nháp hoặc Thất bại.'))
            rec.write({'state': 'processing', 'label_log': False})
        self.env.cr.commit()
        self._start_background_processing()


    # ------------------------------------------------------------------
    # Core processing
    # ------------------------------------------------------------------

    def _start_background_processing(self):
        """Main orchestration. Runs inside its own cursor (thread or cron)."""
        log_lines = []
        try:
            # self._confirm_orders_via_api(log_lines)
            self.order_ids.filtered(lambda o: o.state == 'draft').action_confirm()
            if self.batch_type == 'same':
                self._fetch_and_merge_labels(log_lines)
            self._create_batch_picking(log_lines)
            self.write({'state': 'ready', 'label_log': '\n'.join(log_lines)})
        except Exception as e:
            log_lines.append(f'[LỖI NGHIÊM TRỌNG] {e}\n{traceback.format_exc()}')
            self.write({'state': 'failed', 'label_log': '\n'.join(log_lines)})
        self.env.cr.commit()

    def _get_connector_for_platform(self, platform):
        """Return the active platform connector record, or None."""
        model_name = _PLATFORM_CONNECTOR_MODEL.get(platform)
        if not model_name or model_name not in self.env:
            return None
        return self.env[model_name].sudo().search([('state', '=', 'connected')], limit=1)

    def _confirm_orders_via_api(self, log_lines):
        for order in self.order_ids:
            platform = order.channel_id.platform if order.channel_id else False
            if not platform:
                log_lines.append(f'[SKIP] {order.name}: không xác định được kênh.')
                continue
            connector = self._get_connector_for_platform(platform)
            if not connector:
                log_lines.append(f'[SKIP] {order.name}: connector {platform} chưa kết nối.')
                continue
            ok = connector.confirm_order_shipping(order)
            status = '[OK]' if ok else '[FAIL]'
            log_lines.append(f'{status} {order.name}: xác nhận vận chuyển trên {platform}.')

    def _fetch_and_merge_labels(self, log_lines):
        try:
            from pypdf import PdfReader, PdfWriter
        except ImportError:
            from PyPDF2 import PdfReader, PdfWriter

        writer = PdfWriter()
        has_any = False
        for order in self.order_ids:
            platform = order.channel_id.platform if order.channel_id else False
            if not platform:
                continue
            connector = self._get_connector_for_platform(platform)
            if not connector:
                log_lines.append(f'[SKIP] {order.name}: connector {platform} chưa kết nối, bỏ qua lấy nhãn.')
                continue
            pdf_bytes = connector.fetch_shipping_label(order)
            if not pdf_bytes:
                log_lines.append(f'[FAIL] {order.name}: lấy nhãn thất bại.')
                continue
            try:
                reader = PdfReader(io.BytesIO(pdf_bytes))
                for page in reader.pages:
                    writer.add_page(page)
                has_any = True
                log_lines.append(f'[OK] {order.name}: đã thêm nhãn vào PDF.')
            except Exception as e:
                log_lines.append(f'[FAIL] {order.name}: lỗi đọc PDF nhãn - {e}')

        if has_any:
            buf = io.BytesIO()
            writer.write(buf)
            self.write({
                'label_file': base64.b64encode(buf.getvalue()),
                'label_filename': f'{self.name}_labels.pdf',
            })
            log_lines.append(f'[OK] Đã gộp nhãn thành file: {self.name}_labels.pdf')
        else:
            log_lines.append('[WARN] Không có nhãn nào được lấy thành công.')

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

    @api.model
    def _cron_process_pending_batches(self):
        pending = self.search([('state', '=', 'processing')])
        for batch in pending:
            try:
                batch._process_batch()
            except Exception:
                _logger.exception('Cron: error processing batch %s', batch.name)


class SaleOrderBatch(models.Model):
    _inherit = 'sale.order'

    batch_order_ids = fields.Many2many(
        'cocoon.batch.order',
        'cocoon_batch_order_sale_order_rel',
        'order_id',
        'batch_id',
        string='Batch Orders',
        readonly=True,
    )
    batch_order_count = fields.Integer(
        compute='_compute_batch_order_count',
        string='Batch Orders',
    )

    @api.depends('batch_order_ids')
    def _compute_batch_order_count(self):
        for rec in self:
            rec.batch_order_count = len(rec.batch_order_ids)

    def action_view_batch_orders(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Batch Orders'),
            'res_model': 'cocoon.batch.order',
            'view_mode': 'list,form',
            'domain': [('order_ids', 'in', self.id)],
        }

    def action_create_batch_order(self):
        """Gọi từ nút header ở list view sale.order."""
        return self.env['cocoon.batch.order.wizard'].action_open_wizard_for_orders(self)

    def action_create_mixed_batch_picking(self):
        """Gom đơn mixed: confirm draft orders rồi tạo batch picking trực tiếp, không tạo cocoon.batch.order."""
        if not self:
            raise UserError(_('Vui lòng chọn ít nhất một đơn hàng.'))
        cancelled = self.filtered(lambda o: o.state == 'cancel')
        if cancelled:
            raise UserError(_(
                'Các đơn hàng sau đã bị hủy:\n%s'
            ) % ', '.join(cancelled.mapped('name')))

        self.filtered(lambda o: o.state == 'draft').action_confirm()

        pickings = self.mapped('picking_ids').filtered(
            lambda p: p.state not in ('done', 'cancel')
        )
        if not pickings:
            raise UserError(_('Không có phiếu kho nào để tạo Batch Picking.'))

        batch = self.env['stock.picking.batch'].create({
            'picking_ids': [(6, 0, pickings.ids)],
            'user_id': self.env.uid,
        })
        return {
            'type': 'ir.actions.act_window',
            'name': _('Batch Picking'),
            'res_model': 'stock.picking.batch',
            'view_mode': 'form',
            'res_id': batch.id,
        }

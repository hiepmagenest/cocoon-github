# -*- coding: utf-8 -*-
import base64
import io
import logging
import threading
import traceback

from odoo import api, fields, models, _
from odoo.exceptions import UserError

try:
    from pypdf import PdfReader, PdfWriter
except ImportError:
    from PyPDF2 import PdfReader, PdfWriter

_logger = logging.getLogger(__name__)

# model name → module xmlid ref for its singleton connector record
_PLATFORM_CONNECTOR_MODEL = {
    'shopee': 'shopee.config',
    'tiktok': 'tiktok.config',
}


class CocoonBatchShippingLabel(models.Model):
    _name = 'cocoon.batch.shipping.label'
    _description = 'Cocoon Batch Shipping Label'
    _inherit = ['mail.thread', 'mail.activity.mixin','barcodes.barcode_events_mixin']
    _order = 'create_date desc'

    name = fields.Char(
        string='Mã batch',
        required=True,
        readonly=True,
        copy=False,
        default=lambda self: _('New'),
    )
    order_ids = fields.One2many(
        'sale.order',
        'batch_shipping_id',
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
            ('done', 'Đã in'),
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
    @api.depends('order_ids')
    def _compute_order_count(self):
        for rec in self:
            rec.order_count = len(rec.order_ids)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('cocoon.batch.shipping.label') or _('New')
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


    def action_print_label(self):
        self.ensure_one()
        if not self.label_file:
            raise UserError(_('Chưa có file nhãn để in.'))
        attachment = self.env['ir.attachment'].create({
            'name': self.label_filename or f'{self.name}_labels.pdf',
            'type': 'binary',
            'datas': self.label_file,
            'res_model': self._name,
            'res_id': self.id,
            'mimetype': 'application/pdf',
        })
        self.write({'state': 'done'})
        return {
            'type': 'ir.actions.act_url',
            'url': f'/web/content/{attachment.id}?download=true',
            'target': 'new',
        }

    def action_retry_labels(self):
        """Retry fetching shipping labels only for orders that failed previously."""
        self.ensure_one()
        failed_orders = self.label_error_ids.mapped('order_id')
        if not failed_orders:
            raise UserError(_('Không có đơn hàng nào cần in lại nhãn.'))
        log_lines = list((self.label_log or '').split('\n'))
        log_lines.append('--- Retry labels ---')
        self._confirm_orders_via_api(log_lines, orders=failed_orders)
        self._fetch_and_merge_labels(log_lines, orders=failed_orders)
        vals = {'label_log': '\n'.join(log_lines)}
        if not self.label_error_ids:
            vals['state'] = 'ready'
        self.write(vals)


    # ------------------------------------------------------------------
    # Core processing
    # ------------------------------------------------------------------

    def _start_background_processing(self):
        """Main orchestration. Runs inside its own cursor (thread or cron)."""
        log_lines = []
        try:
            self._confirm_orders_via_api(log_lines)
            self.order_ids.filtered(lambda o: o.state == 'draft').action_confirm()
            self._fetch_and_merge_labels(log_lines)
            final_state = 'ready' if not self.label_error_ids else 'processing'
            self.write({'state': final_state, 'label_log': '\n'.join(log_lines)})
        except Exception as e:
            log_lines.append(f'[LỖI NGHIÊM TRỌNG] {e}\n{traceback.format_exc()}')
            self.write({'state': 'failed', 'label_log': '\n'.join(log_lines)})

    def _get_connector_for_platform(self, platform):
        """Return the active platform connector record, or None."""
        model_name = _PLATFORM_CONNECTOR_MODEL.get(platform)
        if not model_name or model_name not in self.env:
            return None
        return self.env[model_name].sudo().search([('state', '=', 'connected')], limit=1)

    def _confirm_orders_via_api(self, log_lines=[], orders=None):
        target_orders = orders if orders is not None else self.order_ids
        _BATCH_PLATFORMS = {'shopee', 'tiktok'}
        platform = self.channel_id.platform
        if platform in _BATCH_PLATFORMS:
            connector = self._get_connector_for_platform(platform)
            if connector:
                connector.batch_confirm_orders(target_orders, log_lines)
            else:
                log_lines.append(f'[SKIP] error: connector {platform} chưa kết nối.')

        else:
            for order in target_orders:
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

    def _fetch_and_merge_labels(self, log_lines, orders=None):
        target_orders = orders if orders is not None else self.order_ids
        if orders:
            # Remove error records for retried orders before re-attempting
            self.label_error_ids.filtered(lambda e: e.order_id in orders).unlink()

        writer = PdfWriter()
        # When retrying, carry over pages from the existing label file
        if orders and self.label_file:
            existing = PdfReader(io.BytesIO(base64.b64decode(self.label_file)))
            for page in existing.pages:
                writer.add_page(page)
        has_any = bool(writer.pages)

        # Shopee: batch fetch
        if self.channel_id.platform == 'shopee':
            connector = self._get_connector_for_platform('shopee')
            if connector:
                pdf_bytes, label_errors = connector.batch_fetch_shipping_labels(target_orders, log_lines)
                if pdf_bytes:
                    reader = PdfReader(io.BytesIO(pdf_bytes))
                    for page in reader.pages:
                        writer.add_page(page)
                    has_any = True
                for order, err_msg in label_errors.items():
                    self.env['cocoon.batch.label.error'].create({
                        'batch_id': self.id,
                        'order_id': order.id,
                        'error_message': err_msg,
                    })
            else:
                log_lines.append(f'[SKIP] error: connector shopee chưa kết nối, bỏ qua lấy nhãn.')

        # Other platforms: per-order (Shopee already handled in batch above)
        else:
            for order in target_orders:
                platform = order.channel_id.platform if order.channel_id else False
                if not platform:
                    continue
                connector = self._get_connector_for_platform(platform)
                if not connector:
                    log_lines.append(f'[SKIP] {order.name}: connector {platform} chưa kết nối, bỏ qua lấy nhãn.')
                    continue
                try:
                    pdf_bytes = connector.fetch_shipping_label(order)
                    if not pdf_bytes:
                        raise Exception('API không trả về dữ liệu nhãn vận chuyển.')
                    reader = PdfReader(io.BytesIO(pdf_bytes))
                    for page in reader.pages:
                        writer.add_page(page)
                    has_any = True
                    log_lines.append(f'[OK] {order.name}: đã thêm nhãn vào PDF.')
                except Exception as e:
                    log_lines.append(f'[FAIL] {order.name}: {e}')
                    self.env['cocoon.batch.label.error'].create({
                        'batch_id': self.id,
                        'order_id': order.id,
                        'error_message': str(e),
                    })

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


class CocoonBatchLabelError(models.Model):
    _name = 'cocoon.batch.label.error'
    _description = 'Batch Label Error'
    _order = 'id asc'

    batch_id = fields.Many2one('cocoon.batch.shipping.label', required=True, ondelete='cascade')
    order_id = fields.Many2one('sale.order', string='Đơn hàng', required=True)
    error_message = fields.Char(string='Mô tả lỗi', readonly=True)

    def action_retry_single(self):
        self.ensure_one()
        batch = self.batch_id
        log_lines = list((batch.label_log or '').split('\n'))
        log_lines.append(f'--- Retry đơn {self.order_id.name} ---')
        batch._confirm_orders_via_api(log_lines, orders=self.order_id)
        batch._fetch_and_merge_labels(log_lines, orders=self.order_id)
        vals = {'label_log': '\n'.join(log_lines)}
        if not batch.label_error_ids:
            vals['state'] = 'ready'
        batch.write(vals)

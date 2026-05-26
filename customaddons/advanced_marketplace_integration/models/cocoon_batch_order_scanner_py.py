from odoo import api, fields, models, _


class CocoonBatchOrderScanner(models.Model):
    _name = 'cocoon.batch.order.scanner'
    _description = 'Batch Order Barcode Scanner'
    _inherit = ['barcodes.barcode_events_mixin']

    batch_shipping_id = fields.Many2one('cocoon.batch.order', string='Batch Order')
    last_barcode = fields.Char(string='Barcode vừa quét', readonly=True)
    found = fields.Boolean(string='Tìm thấy', readonly=True)
    scanned_order_id = fields.Many2one('sale.order', string='Đơn vừa quét')
    pending_order_id = fields.Many2one('sale.order', string='Đơn chờ xác nhận')
    order_ids = fields.Many2many('sale.order', string='Danh sách đơn', compute='_compute_order_ids')
    scanned_count = fields.Integer(string='Đã quét', compute='_compute_scanned_count')
    total_count = fields.Integer(string='Tổng đơn', compute='_compute_scanned_count')

    @api.depends('batch_shipping_id')
    def _compute_order_ids(self):
        for rec in self:
            rec.order_ids = rec.batch_shipping_id.order_ids

    @api.depends('batch_shipping_id', 'batch_shipping_id.order_ids', 'batch_shipping_id.order_ids.is_scanner')
    def _compute_scanned_count(self):
        for rec in self:
            orders = rec.batch_shipping_id.order_ids
            rec.total_count = len(orders)
            rec.scanned_count = sum(1 for o in orders if o.is_scanner)

    def on_barcode_scanned(self, barcode):
        self.ensure_one()
        barcode = (barcode or '').strip()
        if not barcode:
            return
        order = self.env['sale.order'].search([('name', '=', barcode)], limit=1)
        self.last_barcode = barcode
        self.found = bool(order)
        self.scanned_order_id = False
        self.pending_order_id = False
        if not order:
            return
        if self.batch_shipping_id and order in self.batch_shipping_id.order_ids:
            self.scanned_order_id = order.id
        elif self.batch_shipping_id:
            self.pending_order_id = order.id
            return {
                'warning': {
                    'title': _('Đơn hàng không thuộc batch'),
                    'message': _('Đơn %s chưa có trong batch này. Nhấn "Thêm vào batch" bên dưới để xác nhận.') % order.name,
                }
            }

    def _reload(self):
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_confirm_scan(self):
        self.ensure_one()
        if self.scanned_order_id:
            self.scanned_order_id.write({'is_scanner': True})
        self.write({
            'scanned_order_id': False,
            'found': False
        })
        return self._reload()

    def action_confirm_add_to_batch(self):
        self.ensure_one()
        order = self.pending_order_id
        batch = self.batch_shipping_id
        if order and batch:
            batch.write({'order_ids': [(4, order.id)]})
            order.write({'is_scanner': True})
            if order.state == 'draft':
                order.action_confirm()
            log_lines = []
            batch._auto_validate_pick_pack(log_lines, orders=order)

            # Fetch label nếu batch type same
            if batch.batch_type == 'same':
                batch._fetch_and_merge_labels(log_lines, orders=order)

            # Gom picking vào picking batch hiện tại (cùng operation type)
            if batch.picking_batch_id:
                batch_type = batch.picking_batch_id.picking_type_id
                new_pickings = order.picking_ids.filtered(
                    lambda p: p.state not in ('done', 'cancel') and p.picking_type_id == batch_type
                )
                if new_pickings:
                    batch.picking_batch_id.write({'picking_ids': [(4, p.id) for p in new_pickings]})

            if log_lines:
                batch.write({'label_log': (batch.label_log or '') + '\n' + '\n'.join(log_lines)})

        self.write({'pending_order_id': False, 'found': False})
        return self._reload()

    def action_reject_add_to_batch(self):
        self.ensure_one()
        self.write({'pending_order_id': False, 'found': False})
        return self._reload()
# -*- coding: utf-8 -*-
import base64
import io
import logging
import threading
import traceback

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)

# model name → module xmlid ref for its singleton connector record
_PLATFORM_CONNECTOR_MODEL = {
    'shopee': 'shopee.config',
    'tiktok': 'tiktok.config',
}


class CocoonBatchOrder(models.Model):
    _name = 'cocoon.batch.order'
    _description = 'Cocoon Batch Order'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'barcodes.barcode_events_mixin']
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
    order_ids = fields.One2many(
        'sale.order',
        'batch_order_id',
        string='Đơn hàng',
    )
    cocoon_batch_order_line_ids = fields.One2many('cocoon.batch.order.line', 'batch_order_id', string='Sản phẩm trong batch')
    order_type = fields.Selection(
        selection=[
            ("shipping", "Giao hàng"),
            ("return", "Hoàn hàng"),
            ("cancel", "Hủy hàng")
        ],
        string="Loại",
        default="shipping",
        tracking=True,
        required=True,
        copy=False,
        help="Loại đơn hàng trong biên bản bàn giao"
    )
    order_count = fields.Integer(string='Số đơn', compute='_compute_order_count')
    scanned_count = fields.Integer(string='Đã quét', compute='_compute_scanned_count')
    coordinator_id = fields.Many2one('res.users', string='Nhân viên điều phối', tracking=True)
    state = fields.Selection(
        selection=[
            ('draft', 'Nháp'),
            ('processing', 'Đang xử lý'),
            ('ready', 'Sẵn sàng'),
            ('failed', 'Thất bại'),
            ('done', 'Đã xác nhận')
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
        string='Sàn TMĐT',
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
    picking_batch_name = fields.Char(related='picking_batch_id.name', string='Batch Picking', readonly=True)
    return_picking_ids = fields.Many2many(
        comodel_name='stock.picking',
        relation='cocoon_batch_return_picking_rel',
        column1='batch_id',
        column2='picking_id',
        string='Phiếu hoàn hàng',
        copy=False,
    )
    return_picking_count = fields.Integer(string='Số phiếu hoàn', compute='_compute_return_picking_count')

    cocoon_return_product_ids = fields.One2many(
        comodel_name="cocoon.return.product",
        inverse_name="batch_id",
        copy=False,
    )

    def action_print_bbbg(self):
        pass

    def action_print_goods_document(self):
        self.ensure_one()
        self._process_on_print()
        return self.env.ref('advanced_marketplace_integration.action_report_cocoon_batch_goods').report_action(self)

    def action_print_tracking_list(self):
        self.ensure_one()
        self._process_on_print()
        return self.env.ref('advanced_marketplace_integration.action_report_cocoon_batch_tracking').report_action(self)

    def _process_on_print(self):
        """Tạo batch picking (nếu chưa có) và chuyển state → done."""
        self.ensure_one()
        if not self.picking_batch_id:
            pickings = self.order_ids.picking_ids.filtered(
                lambda p: p.state not in ('done', 'cancel')
            )
            ware_houses = self.env['stock.warehouse'].search([])
            out_type_ids = ware_houses.mapped('out_type_id')
            pickings = pickings.filtered(lambda p: p.picking_type_id in out_type_ids)
            if pickings:
                picking_type = pickings[0].picking_type_id
                batch = self.env['stock.picking.batch'].create({
                    'picking_type_id': picking_type.id,
                    'picking_ids': [(6, 0, pickings.ids)],
                })
                self.picking_batch_id = batch.id
        self.state = 'done'

    @api.depends('order_ids')
    def _compute_order_count(self):
        for rec in self:
            rec.order_count = len(rec.order_ids)

    def _sync_batch_order_lines(self):
        BatchLine = self.env['cocoon.batch.order.line']
        for rec in self:
            # Tính tổng qty theo product
            qty_by_product = {}
            for line in rec.order_ids.order_line:
                if not line.product_id:
                    continue
                pid = line.product_id.id
                qty_by_product.setdefault(pid, 0.0)
                qty_by_product[pid] += line.product_uom_qty

            existing = {bl.product_id.id: bl for bl in rec.cocoon_batch_order_line_ids}

            # Update hoặc create
            kept_ids = []
            for pid, qty in qty_by_product.items():
                if pid in existing:
                    existing[pid].product_uom_qty = qty
                    kept_ids.append(existing[pid].id)
                else:
                    new_line = BatchLine.create({
                        'batch_order_id': rec.id,
                        'product_id': pid,
                        'product_uom_qty': qty
                    })
                    kept_ids.append(new_line.id)

            # Xóa line không còn sản phẩm nào trong batch
            rec.cocoon_batch_order_line_ids.filtered(lambda l: l.id not in kept_ids).unlink()


    @api.depends('order_ids.is_scanner')
    def _compute_scanned_count(self):
        for rec in self:
            rec.scanned_count = sum(1 for o in rec.order_ids if o.is_scanner)


    @api.depends('return_picking_ids')
    def _compute_return_picking_count(self):
        for rec in self:
            rec.return_picking_count = len(rec.return_picking_ids)

    @api.onchange('order_type')
    def _onchange_order_type(self):
        # Check if changing order_type when return products exist
        if self._origin.order_type and self._origin.order_type != self.order_type:
            if self.cocoon_return_product_ids:
                # Prevent the change and show warning
                self.order_type = self._origin.order_type
                return {
                    'warning': {
                        'title': _('Cảnh báo'),
                        'message': _('Thay đổi loại biên bản sẽ xóa toàn bộ đơn hàng đã scan. '
                                   'Vui lòng sử dụng nút "Đổi loại biên bản" để xác nhận thay đổi.'),
                    }
                }

        if self.order_type == "shipping":
            self.batch_type = "same"
        else:
            self.batch_type = "none"

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                if vals.get("order_type") == "shipping":
                    vals['name'] = self.env['ir.sequence'].next_by_code('cocoon.batch.order')
                elif vals.get("order_type") == "return":
                    vals['name'] = self.env['ir.sequence'].next_by_code('cocoon.batch.return.order')
                elif vals.get("order_type") == "cancel":
                    vals['name'] = self.env['ir.sequence'].next_by_code('cocoon.batch.cancel.order')
                else:
                    vals['name'] = _('New')
        records = super().create(vals_list)
        records._sync_batch_order_lines()
        return records

    def write(self, vals):
        result = super().write(vals)
        if 'order_ids' in vals:
            self._sync_batch_order_lines()
        return result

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

    def action_change_order_type_wizard(self):
        """Open wizard to confirm order type change"""
        self.ensure_one()

        # Determine new type (toggle)
        new_type = 'shipping' if self.order_type == 'return' else 'return'

        # Create wizard
        wizard = self.env['cocoon.batch.change.type.wizard'].create({
            'batch_id': self.id,
            'new_type': new_type,
        })

        return {
            'type': 'ir.actions.act_window',
            'name': _('Xác nhận thay đổi loại biên bản'),
            'res_model': 'cocoon.batch.change.type.wizard',
            'res_id': wizard.id,
            'view_mode': 'form',
            'target': 'new',  # Opens as a dialog
        }

    def action_confirm_return(self):
        self.ensure_one()
        if not self.cocoon_return_product_ids:
            raise UserError(_('Không có sản phẩm hoàn nào để xác nhận.'))

        # Check if all type quantities are 0 (not classified at all)
        not_classified = self.cocoon_return_product_ids.filtered(
            lambda l: l.missing_type1_qty == 0 and l.missing_type2_qty == 0 and l.missing_type3_qty == 0 and l.missing_type4_qty == 0
        )
        if not_classified:
            details = '\n'.join(
                f'- {l.order_id.name} / {l.product_id.display_name} (Mã gói: {l.return_package_id or "N/A"})'
                for l in not_classified
            )
            raise UserError(_('Các sản phẩm sau chưa được phân loại:\n%s') % details)

        type_locations = self._get_or_create_return_type_locations()
        parent_location = self.env.ref('advanced_marketplace_integration.cocoon_return_location_parent')
        customer_location = self.env.ref('stock.stock_location_customers')
        picking_type = self._get_return_picking_type()

        # Group quantities by product and type across ALL orders
        product_data = {}  # {product_id: {product: product_obj, total_qty: float, types: {type_num: qty}}}
        for line in self.cocoon_return_product_ids:
            if not line.product_id:
                continue

            if line.product_id.id not in product_data:
                product_data[line.product_id.id] = {
                    'product': line.product_id,
                    'total_qty': 0,
                    'types': {}
                }

            # Add to total quantity from line.quantity field
            product_data[line.product_id.id]['total_qty'] += line.quantity

            # Track type quantities for move lines
            for type_num in (1, 2, 3, 4):
                qty = getattr(line, f'missing_type{type_num}_qty')
                if qty > 0:
                    if type_num not in product_data[line.product_id.id]['types']:
                        product_data[line.product_id.id]['types'][type_num] = 0
                    product_data[line.product_id.id]['types'][type_num] += qty

        if not product_data:
            raise UserError(_('Không có sản phẩm nào có số lượng theo loại > 0 để tạo phiếu.'))

        # Create ONE picking for all returns
        picking = self.env['stock.picking'].create({
            'origin': self.name,
            'picking_type_id': picking_type.id,
            'location_id': customer_location.id,
            'location_dest_id': parent_location.id,
        })

        # Create one move per product with total quantity
        for product_id, data in product_data.items():
            product = data['product']
            total_qty = data['total_qty']
            types = data['types']

            if total_qty <= 0:
                continue

            # Create stock move in confirmed state with parent location as destination
            move = self.env['stock.move'].create({
                'product_id': product.id,
                'product_uom': product.uom_id.id,
                'product_uom_qty': total_qty,
                'location_id': customer_location.id,
                'location_dest_id': parent_location.id,
                'picking_id': picking.id,
                'state': 'confirmed',
            })

            # Create separate move lines for each type location
            for type_num, qty in types.items():
                if qty <= 0:
                    continue

                self.env['stock.move.line'].create({
                    'move_id': move.id,
                    'product_id': product.id,
                    'product_uom_id': product.uom_id.id,
                    'quantity': qty,
                    'location_id': customer_location.id,
                    'location_dest_id': type_locations[type_num].id,
                    'picking_id': picking.id,
                    'state': 'assigned',
                })

            # Set move to assigned state after move lines are created
            move.write({'state': 'assigned'})

        self.write({
            'return_picking_ids': [(4, picking.id)],
            'state': 'ready',
        })

    def _get_or_create_return_type_locations(self):
        mod = 'advanced_marketplace_integration'
        locations = {}

        # Try to get existing locations, create if not exists
        for type_num in (1, 2, 3, 4):
            try:
                locations[type_num] = self.env.ref(f'{mod}.cocoon_return_location_type{type_num}')
            except ValueError:
                # Location doesn't exist, create it
                parent_location = self.env.ref(f'{mod}.cocoon_return_location_parent')
                locations[type_num] = self.env['stock.location'].create({
                    'name': f'Return Type {type_num}',
                    'usage': 'internal',
                    'location_id': parent_location.id,
                })

        return locations

    def _get_return_picking_type(self):
        picking_type = self.env['stock.picking.type'].search([
            ('code', '=', 'incoming'),
            ('warehouse_id', '!=', False),
        ], limit=1)
        if not picking_type:
            raise UserError(_('Không tìm thấy loại phiếu nhập kho. Vui lòng kiểm tra cấu hình kho.'))
        return picking_type

    def on_barcode_scanned(self, barcode):
        self.ensure_one()
        barcode = (barcode or '').strip()
        if not barcode:
            return

        def warn(msg):
            return {'warning': {'title': _('Không hợp lệ'), 'message': msg}}

        if not self.channel_id:
            return warn(_('Scan khi chưa nhập thông tin → Vui lòng chọn Sàn trước khi scan.'))
        if not self.marketplace_shipping_id:
            return warn(_('Scan khi chưa nhập thông tin → Vui lòng chọn Đơn vị vận chuyển trước khi scan.'))

        order = self.env['sale.order'].search([('tracking_number', '=', barcode)], limit=1)
        if not order:
            return warn(_('Không tìm thấy đơn. Vui lòng scan lại'))

        if order.state == 'cancel':
            return warn(_('Đơn đã bị hủy'))
        if self.channel_id and order.channel_id != self.channel_id:
            return warn(_('Đơn không thuộc sàn. Vui lòng kiểm tra lại.'))
        if self.marketplace_shipping_id and order.marketplace_shipping_id != self.marketplace_shipping_id:
            return warn(_('Đơn không thuộc đơn vị vận chuyển đã chọn'))
        if order.batch_order_id and order.batch_order_id != self:
            return warn(_('Đơn đã thuộc biên bản.'))
        if order in self.order_ids:
            return warn(_('Đơn đã có trong biên bản'))
        if self.batch_type == 'same' and self.order_ids:
            batch_pattern = self.order_ids[0].duplicate_order
            if order.duplicate_order != batch_pattern:
                return warn(_('Đơn trùng không cùng với đơn trùng trong biên bản. Vui lòng kiểm tra lại.'))
        order.write({'batch_order_id': self._origin or self.id})

class CocoonReturnProduct(models.Model):
    _name = 'cocoon.return.product'
    _description = 'Product for Return'
    _order = 'id asc'

    batch_id = fields.Many2one(
        comodel_name='cocoon.batch.order',
        required=True,
        ondelete='cascade'
    )
    order_id = fields.Many2one(
        comodel_name="sale.order",
        string="Đơn hàng"
    )
    return_package_id = fields.Char(
        string="Mã gói hoàn (Return ID)",
        help="Return package ID / barcode scanned for this product"
    )
    product_id = fields.Many2one(
        comodel_name="product.product",
        string="Sản phẩm"
    )
    quantity = fields.Integer(
        string="Số lượng"
    )
    missing_qty = fields.Integer(
        string="Số lượng thiếu",
        compute="_compute_missing_qty"
    )
    missing_type1_qty = fields.Integer(
        string="Loại 1",
        default=0,
    )
    missing_type2_qty = fields.Integer(
        string="Loại 2",
        default=0,
    )
    missing_type3_qty = fields.Integer(
        string="Loại 3",
        default=0,
    )
    missing_type4_qty = fields.Integer(
        string="Loại 4",
        default=0,
    )

    @api.depends("order_id", "product_id", "quantity", "missing_type1_qty", "missing_type2_qty", "missing_type3_qty", "missing_type4_qty")
    def _compute_missing_qty(self):
        for record in self:
            record.missing_qty = record.quantity - (record.missing_type1_qty + record.missing_type2_qty + record.missing_type3_qty + record.missing_type4_qty) if record.quantity else 0

    @api.constrains('missing_type1_qty', 'missing_type2_qty', 'missing_type3_qty', 'missing_type4_qty', 'quantity')
    def _check_type_quantities(self):
        for record in self:
            total = record.missing_type1_qty + record.missing_type2_qty + record.missing_type3_qty + record.missing_type4_qty
            if total > record.quantity:
                raise ValidationError(_(
                    'Sản phẩm "%s": tổng số lượng theo loại (%d) vượt quá số lượng hoàn (%d).'
                ) % (record.product_id.display_name, total, record.quantity))

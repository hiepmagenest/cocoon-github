import base64
import io
import random
import datetime
from odoo import models, fields, api, _
from odoo.exceptions import UserError

try:
    from pypdf import PdfWriter
except ImportError:
    from PyPDF2 import PdfWriter


class SaleOrderInherit(models.Model):
    _inherit = 'sale.order'

    channel_id = fields.Many2one(comodel_name='marketplace.channel', string='Sàn TMĐT', copy=False)
    channel_name = fields.Char(related='channel_id.name', string='Sàn TMĐT')
    channel_create_date = fields.Datetime(string='Ngày tạo trên sàn', copy=False)
    customer_name = fields.Char(string='Tên Khách Hàng', copy=False)
    zip_code = fields.Char(string='Mã Code', copy=False)
    api_log_ids = fields.One2many(
        comodel_name='marketplace.api.log',
        inverse_name='res_id',
        domain=[('res_model', '=', 'sale.order')],
        string='API Logs'
    )
    warehouse_id = fields.Many2one(
        comodel_name='stock.warehouse',
        string='Nhà kho',
        copy=False
    )
    marketplace_status = fields.Char(
        string='Trạng thái trên sàn',
        copy=False,
        index=True,
        tracking=True,
        compute='_compute_marketplace_status',
        store=True,
        help='Raw order status synced from the external marketplace / sales channel. '
             'Free text because each marketplace (Shopee, Lazada, Tiki, ...) uses its own vocabulary.',
    )
    marketplace_shipping_id = fields.Many2one(
        comodel_name="marketplace.shipping",
        string="Đơn vị vận chuyển",
    )
    tracking_number = fields.Char(
        string='Mã Vận Đơn',
        copy=False,
        index=True,
        help='External tracking identifier used by marketplace and barcode scanner to look up this order.',
    )
    duplicate_order = fields.Char(
        string='Đơn trùng',
        compute='_compute_duplicate_order',
        store=True,
        copy=False,
        help='Đơn trùng giống về sản phẩm và trạng thái'
    )

    batch_shipping_id = fields.Many2one(
        'cocoon.batch.shipping.label',
        string='Shipping label',
        ondelete='set null',
        index=True,
        readonly=True,
    )
    is_scanner = fields.Boolean(string='Đã quét', default=False, copy=False)
    scan_time = fields.Datetime(string='Thời gian scan', copy=False, readonly=True)
    has_batch_label_error = fields.Boolean(
        compute='_compute_has_batch_label_error',
        store=False,
    )

    @api.depends('batch_shipping_id', 'batch_shipping_id.label_error_ids')
    def _compute_has_batch_label_error(self):
        for order in self:
            order.has_batch_label_error = bool(
                order.batch_shipping_id and
                order.batch_shipping_id.label_error_ids.filtered(
                    lambda e: e.order_id == order
                )
            )

    batch_order_id = fields.Many2one(
        'cocoon.batch.order',
        string='Batch Order',
        ondelete='set null',
        readonly=True,
    )

    def write(self, vals):
        if vals.get('batch_order_id'):
            vals['scan_time'] = fields.Datetime.now()
        result = super().write(vals)
        if 'order_line' in vals or 'batch_order_id' in vals:
            batches = self.mapped('batch_order_id').filtered('id')
            if batches:
                batches._sync_batch_order_lines()
        return result

    def action_print_shipping_label_single(self):
        self.ensure_one()
        platform = self.channel_id.platform if self.channel_id else False
        if not platform:
            raise UserError(_('Đơn hàng chưa được gán kênh bán hàng.'))

        batch_label = self.env['cocoon.batch.shipping.label']
        connector = batch_label._get_connector_for_platform(platform)
        if not connector:
            raise UserError(_(f'Connector {platform} chưa kết nối.'))

        log_lines = []
        if platform == 'shopee':
            pdf_bytes, label_errors = connector.batch_fetch_shipping_labels(self, log_lines)
            if label_errors:
                err_msg = next(iter(label_errors.values()))
                raise UserError(_(f'Không lấy được nhãn: {err_msg}'))
        else:
            pdf_bytes = connector.fetch_shipping_label(self)

        if not pdf_bytes:
            raise UserError(_('API không trả về dữ liệu nhãn vận chuyển.'))

        attachment = self.env['ir.attachment'].create({
            'name': f'{self.name}_label.pdf',
            'type': 'binary',
            'datas': base64.b64encode(pdf_bytes),
            'res_model': self._name,
            'res_id': self.id,
            'mimetype': 'application/pdf',
        })
        return {
            'type': 'ir.actions.act_url',
            'url': f'/web/content/{attachment.id}?download=true',
            'target': 'new',
        }

    def action_view_batch_orders(self):
        self.ensure_one()
        if not self.batch_order_id:
            return
        return {
            'type': 'ir.actions.act_window',
            'name': _('Batch Order'),
            'res_model': 'cocoon.batch.order',
            'view_mode': 'form',
            'res_id': self.batch_order_id.id,
        }

    def action_view_batch_shipping(self):
        self.ensure_one()
        if not self.batch_order_id:
            return
        return {
            'type': 'ir.actions.act_window',
            'name': _('Shipping label'),
            'res_model': 'cocoon.batch.shipping.label',
            'view_mode': 'form',
            'res_id': self.batch_shipping_id.id,
        }

    def action_create_batch_order(self):
        """Gọi từ nút header ở list view sale.order."""
        return self.env['cocoon.batch.order.wizard'].action_open_wizard_for_orders(self)

    def action_create_mixed_batch_picking(self):
        """Gom đơn mixed: confirm draft orders rồi tạo batch picking trực tiếp, không tạo cocoon.batch.shipping.label."""
        if not self:
            raise UserError(_('Vui lòng chọn ít nhất một đơn hàng.'))
        cancelled = self.filtered(lambda o: o.state == 'cancel')
        if cancelled:
            raise UserError(_(
                'Các đơn hàng sau đã bị hủy:\n%s'
            ) % ', '.join(cancelled.mapped('name')))

        self.env['cocoon.batch.shipping.label']._confirm_orders_via_api(orders=self)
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

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('channel_id'):
                channel = self.env['marketplace.channel'].browse(vals['channel_id'])
                if channel.warehouse_id:
                    vals['warehouse_id'] = channel.warehouse_id.id
        return super().create(vals_list)

    @api.onchange('channel_id')
    def _onchange_channel_id(self):
        if self.channel_id and self.channel_id.warehouse_id:
            self.warehouse_id = self.channel_id.warehouse_id

    @api.depends('channel_id', 'order_line', 'order_line.product_id', 'order_line.product_uom_qty', 'marketplace_shipping_id', 'state')
    def _compute_duplicate_order(self):
        for order in self:
            duplicate_order = False
            if order.channel_id:
                # Build order lines dict for current order
                dup_order_name = f"{order.channel_name} - {order.marketplace_shipping_id.name}"
                # Sort order_line by product id
                sorted_lines = order.order_line.sorted(key=lambda l: l.product_id.id)
                for line in sorted_lines:
                    dup_order_name += f" - CODE: {line.product_id.default_code} - QTY: {line.product_uom_qty}"
                duplicate_order = dup_order_name

            order.duplicate_order = duplicate_order

    @api.depends('channel_id')
    def _compute_marketplace_status(self):
        for order in self:
            order.marketplace_status = ""

    def unlink(self):
        res = super().unlink()
        api_log = self.env['marketplace.api.log'].search([('res_model', '=', 'sale.order'), ('res_id', 'in', self.ids)])
        api_log.write({
            'res_id': False,
            'res_model': False,
        })
        return res

    def _cancel_order_and_create_picking_return(self, sale_order):
        sale_order._action_cancel()
        pickings = sale_order.picking_ids.filtered(lambda so: so.state == 'done' and not so.return_id)
        warehouse = self.env['stock.warehouse'].sudo().search([])
        outs = pickings.filtered(lambda p: p.picking_type_id.id in warehouse.mapped('out_type_id').ids)
        packs = pickings.filtered(lambda p: p.picking_type_id.id in warehouse.mapped('pack_type_id').ids)
        picks = pickings.filtered(lambda p: p.picking_type_id.id in warehouse.mapped('pick_type_id').ids)
        pickings = outs + packs + picks
        for picking in pickings:
            return_ids = picking.return_ids.filtered(lambda po: po.state == 'done').move_ids
            product_return_moves = []
            if return_ids:
                for move in picking.move_ids:
                    quantity_returned = sum(move.returned_move_ids.mapped('quantity'))
                    quantity = move.quantity
                    quantity_return = quantity - quantity_returned
                    if quantity_return > 0:
                        product_return_moves.append((0, 0, {
                            'product_id': move.product_id.id,
                            'quantity': quantity_return,
                            'move_id': move.id,
                        }))
            else:
                product_return_moves = [(0, 0, {
                    'product_id': move.product_id.id,
                    'quantity': move.quantity,
                    'move_id': move.id,
                }) for move in picking.move_ids]

            return_wizard = self.env['stock.return.picking'].create([{
                'picking_id': picking.id,
                'product_return_moves': product_return_moves
            }])
            new_picking = return_wizard._create_return()
            for line in new_picking.move_ids:
                move_line_id = line.origin_returned_move_id.move_line_ids.filtered(
                    lambda rec: rec.product_id.id == line.product_id.id)
                line.write({
                    'location_id': move_line_id.location_dest_id.id,
                    'location_dest_id': move_line_id.location_id.id,
                })
            new_picking.button_validate()

    # -------------------------------------------------------------------------
    # Fix demo orders
    # -------------------------------------------------------------------------

    @api.model
    def _cron_fix_demo_orders(self):
        OrderLine = self.env['sale.order.line']

        wrong_discount = OrderLine.search([
            ('order_id.channel_id', 'in', [3, 5]),
            ('product_id', '=', 189),
        ])
        for line in wrong_discount:
            line.write({
                'product_id': 187,
                'price_unit': -random.randint(10, 200) * 1000,
            })
        if wrong_discount:
            self.env.cr.commit()

        shopee_wrong = OrderLine.search([
            ('order_id.channel_id', '=', 1),
            ('product_id', '=', 92),
        ])
        for line in shopee_wrong:
            line.write({
                'product_id': 90,
                'price_unit': -random.randint(10, 200) * 1000,
            })
        if shopee_wrong:
            self.env.cr.commit()

        zero_discount_lines = OrderLine.search([
            ('order_id.channel_id', 'in', [1, 2, 3, 5]),
            ('product_id', 'in', [2, 92, 187]),
            ('price_unit', '=', 0),
        ])
        for line in zero_discount_lines:
            line.write({'price_unit': -random.randint(10, 200) * 1000})
        if zero_discount_lines:
            self.env.cr.commit()

        ship_lines = OrderLine.search([
            ('order_id.channel_id', 'in', [1, 2, 3, 5]),
            ('product_id', '=', 1),
            ('name', '!=', '[SHIPCOST]shipcost'),
        ])
        if ship_lines:
            ship_lines.write({'name': '[SHIPCOST]shipcost'})
            self.env.cr.commit()

    # -------------------------------------------------------------------------
    # Demo data: products + orders per channel
    # -------------------------------------------------------------------------

    @api.model
    def _cron_create_demo_data(self):
        DEMO_PRODUCT_NAMES = [
            'QUẦN SOOC KAKI BE VÀNG LƠ VÊ GẤU',
            'QUẦN SOOC ĐEN TÚI CHÉO',
            'CHÂN VÁY DENIM DÀI XANH CHÀM',
            'ÁO MONGTOGHI BE VAI CHỜM ĐÍNH LOGO',
            'ĐẦM TƠ KEM HAI DÂY',
            'ÁO MONGTOGHI GHI TAY LỠ ĐÍNH LOGO',
            'QUẦN SUÔNG BE VÀNG CẠP XẾP CHÉO',
            'TÚI SABRINA KHAKI',
            'TÚI JULIANA ĐEN',
            'GIÀY ADA XANH',
            'GIÀY SLINGBACK ĐÍNH HOA',
            'GIÀY SLINGBACK QUAI NGANG',
        ]
        products = self.env['product.product'].search([('name', 'in', DEMO_PRODUCT_NAMES)])
        product_ids = products.ids
        if not product_ids:
            return
        self._demo_create_lazada_orders(product_ids)
        self._demo_create_shopee_orders(product_ids)
        self._demo_create_tiktok_orders(product_ids)
        self._demo_create_shopify_orders(product_ids)

    @api.model
    def _demo_create_products(self):
        PRODUCT_NAMES = [
            'QUẦN SOOC KAKI BE VÀNG LƠ VÊ GẤU',
            'QUẦN SOOC ĐEN TÚI CHÉO',
            'CHÂN VÁY DENIM DÀI XANH CHÀM',
            'ÁO MONGTOGHI BE VAI CHỜM ĐÍNH LOGO',
            'ĐẦM TƠ KEM HAI DÂY',
            'ÁO MONGTOGHI GHI TAY LỠ ĐÍNH LOGO',
            'QUẦN SUÔNG BE VÀNG CẠP XẾP CHÉO',
            'TÚI SABRINA KHAKI',
            'TÚI JULIANA ĐEN',
            'GIÀY ADA XANH',
            'GIÀY SLINGBACK ĐÍNH HOA',
            'GIÀY SLINGBACK QUAI NGANG',
        ]

        existing_barcodes = set(
            self.env['product.product'].search([('barcode', '!=', False)]).mapped('barcode')
        )

        def _gen_barcode():
            while True:
                bc = '8976' + str(random.randint(100000000, 999999999))
                if bc not in existing_barcodes:
                    existing_barcodes.add(bc)
                    return bc

        Location = self.env['stock.location']
        stock_locations = []
        for pattern in ['lzda', 'shop', 'tktk', 'WH']:
            loc = Location.search([
                ('complete_name', 'ilike', pattern),
                ('usage', '=', 'internal'),
            ], limit=1)
            if loc:
                stock_locations.append(loc)

        CHANNEL_IDS = [1, 2, 3, 5]

        product_ids = []
        for name in PRODUCT_NAMES:
            existing = self.env['product.product'].search([('name', '=', name)], limit=1)
            if existing:
                product_ids.append(existing.id)
                continue

            product = self.env['product.product'].create({
                'name': name,
                'type': 'consu',
                'barcode': _gen_barcode(),
                'list_price': round(random.randint(5, 30) * 100000),
                'sale_ok': True,
                'channel_ids': [(6, 0, CHANNEL_IDS)],
                'purchase_ok': True,
                'available_in_pos': True,
            })
            product_ids.append(product.id)

        self.env.cr.commit()
        return product_ids

    @api.model
    def _demo_create_lazada_orders(self, product_ids):
        CHANNEL_ID = 2
        PARTNER_ID = 6
        DISCOUNT_PRODUCT_ID = 2
        SHIP_PRODUCT_ID = 1
        ORDER_COUNT = 211

        existing = set(self.search([('lazada_id', '!=', False)]).mapped('lazada_id'))

        def _gen_name():
            prefixes = ['523', '524', '525', '526', '527', '528']
            while True:
                n = random.choice(prefixes) + str(random.randint(100000000, 999999999)) + str(random.randint(100, 999))
                if n not in existing:
                    existing.add(n)
                    return n

        for i in range(ORDER_COUNT):
            name = _gen_name()
            selected = random.sample(product_ids, random.randint(1, min(3, len(product_ids))))
            lines = [(0, 0, {
                'product_id': pid,
                'product_uom_qty': random.randint(1, 3),
                'price_unit': random.randint(300, 5000) * 1000,
            }) for pid in selected]
            lines.append((0, 0, {
                'product_id': DISCOUNT_PRODUCT_ID,
                'product_uom_qty': 1,
                'price_unit': -random.randint(50, 100) * 1000,
            }))
            lines.append((0, 0, {
                'product_id': SHIP_PRODUCT_ID,
                'product_uom_qty': 1,
                'name': '[SHIPCOST]shipcost',
                'price_unit': random.randint(18, 40) * 1000,
            }))
            self.create({
                'name': name,
                'partner_id': PARTNER_ID,
                'channel_id': CHANNEL_ID,
                'lazada_id': name,
                'order_line': lines,
            })
            if (i + 1) % 50 == 0:
                self.env.cr.commit()
        self.env.cr.commit()

    @api.model
    def _demo_create_shopee_orders(self, product_ids):
        CHANNEL_ID = 1
        PARTNER_ID = 169
        DISCOUNT_PRODUCT_ID = 90
        SHIP_PRODUCT_ID = 1
        ORDER_COUNT = 187

        existing = set(self.search([('shopee_id', '!=', False)]).mapped('shopee_id'))
        CHARS = 'ABCDEFGHJKLMNPQRSTUVWXYZ0123456789'
        date_part = datetime.date.today().strftime('%y%m%d')

        def _gen_name():
            while True:
                n = date_part + ''.join(random.choices(CHARS, k=8))
                if n not in existing:
                    existing.add(n)
                    return n

        for i in range(ORDER_COUNT):
            name = _gen_name()
            selected = random.sample(product_ids, random.randint(1, min(3, len(product_ids))))
            lines = [(0, 0, {
                'product_id': pid,
                'product_uom_qty': random.randint(1, 3),
                'price_unit': random.randint(300, 5000) * 1000,
            }) for pid in selected]
            lines.append((0, 0, {
                'product_id': DISCOUNT_PRODUCT_ID,
                'product_uom_qty': 1,
                'price_unit': -random.randint(50, 100) * 1000,
            }))
            lines.append((0, 0, {
                'product_id': SHIP_PRODUCT_ID,
                'product_uom_qty': 1,
                'name': '[SHIPCOST]shipcost',
                'price_unit': random.randint(18, 40) * 1000,
            }))
            self.create({
                'name': name,
                'partner_id': PARTNER_ID,
                'channel_id': CHANNEL_ID,
                'shopee_id': name,
                'order_line': lines,
            })
            if (i + 1) % 50 == 0:
                self.env.cr.commit()
        self.env.cr.commit()

    @api.model
    def _demo_create_tiktok_orders(self, product_ids):
        CHANNEL_ID = 3
        PARTNER_ID = 6
        DISCOUNT_PRODUCT_ID = 187
        SHIP_PRODUCT_ID = 1
        ORDER_COUNT = 253

        existing = set(self.search([
            ('channel_id', '=', CHANNEL_ID),
            ('name', 'like', '5833%'),
        ]).mapped('name'))

        def _gen_name():
            while True:
                n = '5833' + str(random.randint(10000000000000, 99999999999999))
                if n not in existing:
                    existing.add(n)
                    return n

        for i in range(ORDER_COUNT):
            name = _gen_name()
            selected = random.sample(product_ids, random.randint(1, min(3, len(product_ids))))
            lines = [(0, 0, {
                'product_id': pid,
                'product_uom_qty': random.randint(1, 3),
                'price_unit': random.randint(300, 5000) * 1000,
            }) for pid in selected]
            lines.append((0, 0, {
                'product_id': DISCOUNT_PRODUCT_ID,
                'product_uom_qty': 1,
                'price_unit': -random.randint(50, 100) * 1000,
            }))
            lines.append((0, 0, {
                'product_id': SHIP_PRODUCT_ID,
                'product_uom_qty': 1,
                'name': '[SHIPCOST]shipcost',
                'price_unit': random.randint(18, 40) * 1000,
            }))
            self.create({
                'name': name,
                'partner_id': PARTNER_ID,
                'channel_id': CHANNEL_ID,
                'order_line': lines,
            })
            if (i + 1) % 50 == 0:
                self.env.cr.commit()
        self.env.cr.commit()

    @api.model
    def _demo_create_shopify_orders(self, product_ids):
        CHANNEL_ID = 5
        PARTNER_IDS = [74, 41, 76, 15, 31, 85, 183]
        DISCOUNT_PRODUCT_ID = 187
        SHIP_PRODUCT_ID = 1
        ORDER_COUNT = 213

        last = self.search([
            ('channel_id', '=', CHANNEL_ID),
            ('name', 'like', '#%'),
        ], order='id desc', limit=50)
        start_num = 1001
        for o in last:
            try:
                num = int(o.name.lstrip('#'))
                if num >= start_num:
                    start_num = num + 1
            except ValueError:
                pass

        for i in range(ORDER_COUNT):
            name = f'#{start_num + i}'
            selected = random.sample(product_ids, random.randint(1, min(3, len(product_ids))))
            lines = [(0, 0, {
                'product_id': pid,
                'product_uom_qty': random.randint(1, 3),
                'price_unit': random.randint(300, 5000) * 1000,
            }) for pid in selected]
            lines.append((0, 0, {
                'product_id': DISCOUNT_PRODUCT_ID,
                'product_uom_qty': 1,
                'price_unit': -random.randint(50, 100) * 1000,
            }))
            lines.append((0, 0, {
                'product_id': SHIP_PRODUCT_ID,
                'product_uom_qty': 1,
                'name': '[SHIPCOST]shipcost',
                'price_unit': random.randint(18, 40) * 1000,
            }))
            self.create({
                'name': name,
                'partner_id': random.choice(PARTNER_IDS),
                'channel_id': CHANNEL_ID,
                'order_line': lines,
            })
            if (i + 1) % 50 == 0:
                self.env.cr.commit()
        self.env.cr.commit()
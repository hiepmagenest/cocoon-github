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
    return_product_ids = fields.Many2many(
        comodel_name='cocoon.return.product',
        relation='cocoon_return_scanner_product_rel',
        column1='scanner_id',
        column2='product_line_id',
        string='Sản phẩm hoàn đã ghi nhận',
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

        if not self.batch_id.channel_id:
            self.message = _('Batch chưa chọn sàn (channel_id). Vui lòng cập nhật trước khi quét.')
            self.message_type = 'warning'
            return

        result = self._find_sale_order_from_return_package(barcode)
        if not result:
            if not self.message:
                self.message = _('Không tìm thấy đơn hàng cho mã gói: %s') % barcode
                self.message_type = 'danger'
            self.sale_order_id = False
            return

        order, return_orders = result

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

        # Check if this return_package_id has been scanned in another batch
        other_batch_returns = self.env['cocoon.return.product'].sudo().search([
            ('batch_id', '!=', self.batch_id.id),
            ('return_package_id', '=', barcode),
        ])
        if other_batch_returns:
            other_batch = other_batch_returns[0].batch_id
            self.message = _('Cảnh báo: Mã gói %s đã được quét trong batch khác "%s". Vui lòng kiểm tra lại.') % (
                barcode, other_batch.name)
            self.message_type = 'warning'
            self.sale_order_id = order.id
            return

        # Check if this return_package_id has already been scanned in this batch
        existing_returns = self.batch_id.cocoon_return_product_ids.filtered(lambda rp: rp.return_package_id == barcode)
        if existing_returns:
            self.message = _('Cảnh báo: Mã gói %s đã được quét trước đó. Đang cập nhật lại...') % barcode
            self.message_type = 'warning'

        # Get return items for partial returns (TikTok uses 'return_line_items', Shopee uses 'items')
        return_data = return_orders[0] if return_orders else {}
        return_items = return_data.get('return_line_items') or return_data.get('items', [])
        platform = self.batch_id.channel_id.platform
        new_lines = self._create_return_product_lines(order, return_items, platform, barcode)

        if self.batch_id:
            self.batch_id.write({'order_ids': [(4, order.id)]})

        self.sale_order_id = order.id
        self.return_product_ids = [(4, line.id) for line in new_lines]

        # Update message - keep warning if it was a duplicate scan, otherwise show success
        if self.message_type != 'warning':
            self.message = _('Đã ghi nhận %d sản phẩm hoàn cho đơn %s') % (len(new_lines), order.name)
            self.message_type = 'success'

    def _find_sale_order_from_return_package(self, return_package_id):
        """
        Find sale order from return package ID via marketplace API.
        :return: tuple (sale_order, return_orders_data) or False if not found
        """
        platform = self.batch_id.channel_id.platform
        if not platform:
            _logger.warning('cocoon.return.scanner: batch %s has no channel_id set', self.batch_id.name)
            return False

        model_name = _PLATFORM_CONNECTOR_MODEL.get(platform)
        if not model_name or model_name not in self.env:
            _logger.warning('cocoon.return.scanner: no connector model for platform %s', platform)
            return False

        connector = self.env[model_name].sudo().search([('state', '=', 'connected')], limit=1)
        if not connector or not hasattr(connector, 'get_return_order'):
            return False

        result = connector.get_return_order(return_package_id)
        if not result:
            return False

        return_orders = result.get('return_orders', [])

        if not return_orders:
            self.message = _('API %s không trả về thông tin hoàn hàng cho mã: %s') % (platform, return_package_id)
            self.message_type = 'danger'
            return False

        order_id = return_orders[0].get('order_id')
        if not order_id:
            self.message = _('Dữ liệu hoàn hàng từ %s không có order_id (mã: %s)') % (platform, return_package_id)
            self.message_type = 'danger'
            return False

        sale_order = self.env['sale.order'].sudo().search([('name', '=', order_id)], limit=1)
        if not sale_order:
            return False

        return (sale_order, return_orders)

    def _resolve_return_products(self, return_items, sale_order, platform):
        """Map return items from API to {product_id: quantity}."""
        products = {}
        if not return_items or not sale_order:
            return products

        for return_item in return_items:
            product = None
            quantity = 1

            if platform == 'tiktok':
                sku_id = return_item.get('sku_id')
                order_line_item_id = return_item.get('order_line_item_id')
                if sku_id:
                    product = self.env['product.product'].sudo().search([
                        ('tiktok_sku_id', '=', sku_id)
                    ], limit=1)
                if not product and order_line_item_id:
                    order_line = sale_order.order_line.filtered(
                        lambda l: l.tiktok_line_item_id == order_line_item_id
                    )
                    if order_line:
                        product = order_line[0].product_id

            elif platform == 'shopee':
                model_id = str(return_item.get('model_id', ''))
                item_id = str(return_item.get('item_id', ''))
                item_sku = return_item.get('item_sku')
                variation_sku = return_item.get('variation_sku')
                quantity = return_item.get('amount', 1)
                if model_id:
                    product = self.env['product.product'].sudo().search([
                        ('shopee_item_model_id', '=', model_id)
                    ], limit=1)
                if not product and item_id:
                    product = self.env['product.product'].sudo().search([
                        ('shopee_item_id', '=', item_id)
                    ], limit=1)
                if not product and (variation_sku or item_sku):
                    sku = variation_sku or item_sku
                    product = self.env['product.product'].sudo().search([
                        ('barcode', '=', sku)
                    ], limit=1)

            if product:
                products[product.id] = products.get(product.id, 0) + quantity

        return products

    def _create_return_product_lines(self, sale_order, return_items, platform, return_package_id):
        """Create cocoon.return.product lines on the batch for the scanned order."""
        # Remove existing lines for this return_package_id to avoid duplicates on re-scan
        # This allows multiple return packages (with different return_ids) for the same order
        self.env['cocoon.return.product'].sudo().search([
            ('batch_id', '=', self.batch_id.id),
            ('order_id', '=', sale_order.id),
            ('return_package_id', '=', return_package_id),
        ]).unlink()

        products = self._resolve_return_products(return_items, sale_order, platform)
        ReturnProduct = self.env['cocoon.return.product'].sudo()
        new_lines = ReturnProduct

        if products:
            for product_id, qty in products.items():
                new_lines |= ReturnProduct.create({
                    'batch_id': self.batch_id.id,
                    'order_id': sale_order.id,
                    'return_package_id': return_package_id,
                    'product_id': product_id,
                    'quantity': qty,
                })
        else:
            # Fallback: use sale order lines if API returned no item detail
            for ol in sale_order.order_line.filtered(lambda l: l.product_id):
                new_lines |= ReturnProduct.create({
                    'batch_id': self.batch_id.id,
                    'order_id': sale_order.id,
                    'return_package_id': return_package_id,
                    'product_id': ol.product_id.id,
                    'quantity': int(ol.product_uom_qty),
                })

        return new_lines

    def _create_return_pickings(self, pickings, return_items=None, sale_order=None, platform=None):
        """
        Create return pickings, optionally filtering by return_items for partial returns.
        :param pickings: stock.picking recordset
        :param return_items: list of return item dicts from marketplace API (optional)
        :param sale_order: sale.order record (optional, used for matching line items)
        :param platform: platform name ('tiktok' or 'shopee') to determine field mapping
        :return: stock.picking recordset of created return pickings
        """
        new_pickings = self.env['stock.picking']

        # Build a map of products to return quantities
        products_to_return = {}
        if return_items and sale_order:
            for return_item in return_items:
                product = None
                quantity = 1  # Default quantity

                if platform == 'tiktok':
                    # TikTok: each line item = 1 qty, match by sku_id or order_line_item_id
                    sku_id = return_item.get('sku_id')
                    order_line_item_id = return_item.get('order_line_item_id')

                    if sku_id:
                        product = self.env['product.product'].sudo().search([
                            ('tiktok_sku_id', '=', sku_id)
                        ], limit=1)

                    if not product and order_line_item_id:
                        # Try to find via sale order line
                        order_line = sale_order.order_line.filtered(
                            lambda l: l.tiktok_line_item_id == order_line_item_id
                        )
                        if order_line:
                            product = order_line[0].product_id

                    quantity = 1  # Each return line item represents 1 quantity in TikTok

                elif platform == 'shopee':
                    # Shopee: match by model_id, item_id, or SKU, and use 'amount' for quantity
                    model_id = str(return_item.get('model_id', ''))
                    item_id = str(return_item.get('item_id', ''))
                    item_sku = return_item.get('item_sku')
                    variation_sku = return_item.get('variation_sku')
                    quantity = return_item.get('amount', 1)

                    # Try matching by model_id (preferred)
                    if model_id:
                        product = self.env['product.product'].sudo().search([
                            ('shopee_item_model_id', '=', model_id)
                        ], limit=1)

                    # Fallback to item_id
                    if not product and item_id:
                        product = self.env['product.product'].sudo().search([
                            ('shopee_item_id', '=', item_id)
                        ], limit=1)

                    # Fallback to SKU (barcode)
                    if not product and (variation_sku or item_sku):
                        sku = variation_sku or item_sku
                        product = self.env['product.product'].sudo().search([
                            ('barcode', '=', sku)
                        ], limit=1)

                if product:
                    products_to_return[product.id] = products_to_return.get(product.id, 0) + quantity

        # Check if there's an existing return picking for any of the pickings (draft/assigned state)
        # All returns from the same order should go into the same return picking
        existing_return = self.env['stock.picking']
        for picking in pickings:
            existing_returns = picking.return_ids.filtered(lambda r: r.state in ('draft', 'assigned', 'confirmed'))
            if existing_returns:
                existing_return = existing_returns[0]
                break

        if existing_return:
            # Add new products to the existing return picking
            new_pickings |= existing_return
            moves_to_add = []

            if products_to_return:
                # Partial return: only add products in products_to_return that aren't already in the return
                existing_product_ids = existing_return.move_ids.mapped('product_id.id')

                for picking in pickings:
                    for move in picking.move_ids:
                        product_id = move.product_id.id
                        if product_id in products_to_return and product_id not in existing_product_ids:
                            qty_to_return = min(products_to_return[product_id], move.quantity)
                            if qty_to_return > 0:
                                # Create new stock move for this product in the existing return picking
                                moves_to_add.append({
                                    'product_id': move.product_id.id,
                                    'product_uom_qty': qty_to_return,
                                    'product_uom': move.product_uom.id,
                                    'picking_id': existing_return.id,
                                    'location_id': existing_return.location_id.id,
                                    'location_dest_id': existing_return.location_dest_id.id,
                                    'origin_returned_move_id': move.id,
                                    'to_refund': True,
                                })
                                products_to_return[product_id] -= qty_to_return

            if moves_to_add:
                self.env['stock.move'].sudo().create(moves_to_add)
        else:
            # No existing return picking, create a new one
            for picking in pickings:
                # Build return moves based on return_items if provided
                product_return_moves = []
                if products_to_return:
                    # Partial return: only return products in products_to_return
                    for move in picking.move_ids:
                        if move.product_id.id in products_to_return:
                            qty_to_return = min(products_to_return[move.product_id.id], move.quantity)
                            if qty_to_return > 0:
                                product_return_moves.append((0, 0, {
                                    'product_id': move.product_id.id,
                                    'quantity': qty_to_return,
                                    'move_id': move.id,
                                }))
                                # Reduce the remaining quantity to return
                                products_to_return[move.product_id.id] -= qty_to_return
                else:
                    # Full return: return all products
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
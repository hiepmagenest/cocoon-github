from odoo import api, fields, models


class SaleOrderStatusScanner(models.TransientModel):
    _name = 'sale.order.status.scanner'
    _description = 'Sale Order Status Scanner'
    _inherit = ['barcodes.barcode_events_mixin']
    _rec_name = 'last_barcode'

    last_barcode = fields.Char(string='Last Scanned Barcode', readonly=True)
    found = fields.Boolean(string='Order Found', readonly=True)

    order_id = fields.Many2one('sale.order', string='Order', readonly=True)
    order_name = fields.Char(related='order_id.name', string='Order Reference', readonly=True)
    order_state = fields.Selection(related='order_id.state', string='Order State', readonly=True)
    invoice_status = fields.Selection(related='order_id.invoice_status', string='Invoice Status', readonly=True)
    marketplace_status = fields.Char(related='order_id.marketplace_status', string='Marketplace Status', readonly=True)
    partner_id = fields.Many2one(related='order_id.partner_id', string='Customer', readonly=True)
    user_id = fields.Many2one(related='order_id.user_id', string='Salesperson', readonly=True)
    date_order = fields.Datetime(related='order_id.date_order', string='Order Date', readonly=True)
    commitment_date = fields.Datetime(related='order_id.commitment_date', string='Delivery Date', readonly=True)
    amount_untaxed = fields.Monetary(related='order_id.amount_untaxed', string='Untaxed Amount', readonly=True)
    amount_tax = fields.Monetary(related='order_id.amount_tax', string='Taxes', readonly=True)
    amount_total = fields.Monetary(related='order_id.amount_total', string='Total', readonly=True)
    currency_id = fields.Many2one(related='order_id.currency_id', readonly=True)
    tracking_number = fields.Char(related='order_id.tracking_number', string='Tracking Number', readonly=True)
    order_line_ids = fields.Many2many(
        'sale.order.line',
        compute='_compute_order_line_ids',
        string='Order Lines',
    )

    @api.depends('order_id')
    def _compute_order_line_ids(self):
        for record in self:
            record.order_line_ids = record.order_id.order_line

    def on_barcode_scanned(self, barcode):
        self.ensure_one()
        barcode = (barcode or '').strip()
        if not barcode:
            return
        SaleOrder = self.env['sale.order']
        order = SaleOrder.search([('tracking_number', '=', barcode)], limit=1)
        self.last_barcode = barcode
        self.order_id = order.id if order else False
        self.found = bool(order)
from odoo import models, fields, api


class SaleOrderInherit(models.Model):
    _inherit = 'sale.order'

    tiktok_package_id = fields.Char(
        copy=False,
        string="TikTok Package ID"
    )

    tiktok_order_status = fields.Selection(
        selection=[
            ('unpaid', 'UNPAID'),
            ('on_hold', 'ON HOLD'),
            ('awaiting_shipment', 'AWAITING SHIPMENT'),
            ('awaiting_collection', 'AWAITING COLLECTION'),
            ('cancel', 'CANCEL'),
            ('cancelled', 'CANCELLED'),
            ('in_transit', 'IN TRANSIT'),
            ('delivered', 'DELIVERED'),
            ('completed', 'COMPLETED'),
        ],
        string="Tiktok Order Status"
    )

    # Payment Tiktok Info
    tiktok_sub_total = fields.Monetary(
        string="TikTok Sub Total"
    )
    tiktok_shipping_fee = fields.Monetary(
        string="TikTok Shipping Fee"
    )
    tiktok_seller_discount = fields.Monetary(
        string="TikTok Seller Discount"
    )
    tiktok_platform_discount = fields.Monetary(
        string="TikTok Platform Discount"
    )
    tiktok_payment_platform_discount = fields.Monetary(
        string="TikTok Payment Platform Discount"
    )
    tiktok_payment_discount_service_fee = fields.Monetary(
        string="TikTok Payment Discount Service Fee"
    )
    tiktok_total_amount = fields.Monetary(
        string="TikTok Total Amount"
    )
    tiktok_original_total_product_price = fields.Monetary(
        string="TikTok Original Total Product Price"
    )
    tiktok_original_shipping_fee = fields.Monetary(
        string="TikTok Original Shipping Fee"
    )
    tiktok_shipping_fee_seller_discount = fields.Monetary(
        string="TikTok Shipping Fee Seller Discount"
    )
    tiktok_shipping_fee_platform_discount = fields.Monetary(
        string="TikTok Shipping Fee Platform Discount"
    )
    tiktok_shipping_fee_cofunded_discount = fields.Monetary(
        string="TikTok Shipping Fee Cofunded Discount"
    )
    tiktok_tax = fields.Monetary(
        string="TikTok Tax"
    )
    tiktok_small_order_fee = fields.Monetary(
        string="TikTok Small Order Fee"
    )
    tiktok_shipping_fee_tax = fields.Monetary(
        string="TikTok Shipping Fee Tax"
    )
    tiktok_product_tax = fields.Monetary(
        string="TikTok Product Tax"
    )
    tiktok_retail_delivery_fee = fields.Monetary(
        string="TikTok Retail Delivery Fee"
    )
    tiktok_buyer_service_fee = fields.Monetary(
        string="TikTok Buyer Service Fee"
    )
    tiktok_handling_fee = fields.Monetary(
        string="TikTok Handling Fee"
    )
    tiktok_shipping_insurance_fee = fields.Monetary(
        string="TikTok Shipping Insurance Fee"
    )
    tiktok_item_insurance_fee = fields.Monetary(
        string="TikTok Item Insurance Fee"
    )
    tiktok_item_insurance_tax = fields.Monetary(
        string="TikTok Item Insurance Tax"
    )

    # Tracking number
    tiktok_tracking_number = fields.Char(
        string="Tiktok Tracking Number"
    )

    channel_name = fields.Char(
        string='Channel',
        copy=False
    )
    order_missing = fields.Char(
        string='Order Missing',
    )

    @api.depends('channel_id', 'tiktok_order_status')
    def _compute_marketplace_status(self):
        super(SaleOrderInherit, self)._compute_marketplace_status()
        tiktok_channel = self.env.ref('advanced_marketplace_integration.channel_tiktok', raise_if_not_found=False)
        for order in self:
            if order.channel_id == tiktok_channel and order.tiktok_order_status:
                order.marketplace_status = dict(order._fields['tiktok_order_status'].selection).get(order.tiktok_order_status, '')
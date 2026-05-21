from odoo import models, fields


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    tiktok_line_item_id = fields.Char(
        string="Tiktok Line Item ID"
    )
    tiktok_display_status = fields.Char(
        string="Tiktok Display Status"
    )

    # SKU
    tiktok_sku_id = fields.Char(
        string="Tiktok Sku ID",
        related="product_id.tiktok_sku_id"
    )

    # Package
    tiktok_package_id = fields.Char(
        string="Tiktok Package ID"
    )
    tiktok_package_status = fields.Char(
        string="Tiktok Package Status"
    )

    # Discount
    tiktok_platform_discount = fields.Monetary(
        string="Tiktok Platform Discount"
    )
    tiktok_seller_discount = fields.Monetary(
        string="Tiktok Seller Discount"
    )

    # Tracking number
    tiktok_tracking_number = fields.Char(
        string="Tiktok Tracking Number"
    )
    missing_product = fields.Char()
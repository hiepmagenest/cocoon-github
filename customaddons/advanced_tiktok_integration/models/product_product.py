from odoo import models, fields


class ProductProduct(models.Model):
    _inherit = "product.product"

    tiktok_item_id = fields.Char(
        string="Tiktok Item ID",
        copy=False
    )
    tiktok_sku_id = fields.Char(
        string="Tiktok SKU ID",
        copy=False
    )
    need_sync_to_tiktok = fields.Boolean(
        string="Need to Sync to Tiktok",
        default=False,
        copy=False
    )
    last_synced_to_tiktok = fields.Datetime(
        string='Last synced to Tiktok',
        copy=False
    )
    tiktok_update_inventory_count = fields.Integer(
        string="Tiktok Update Inventory Count"
    )
    tiktok_category_id = fields.Many2one(
        comodel_name='tiktok.category',
        string='Tiktok Category',
        ondelete='set null',
    )

    def _deactive_marketplace_product(self):
        super()._deactive_marketplace_product()
        tiktok_config = self.env.ref('advanced_tiktok_integration.tiktok_config_data').sudo()
        tiktok_config.deactivate_tiktok_products(self)

    def _active_marketplace_product(self):
        super()._active_marketplace_product()
        tiktok_config = self.env.ref('advanced_tiktok_integration.tiktok_config_data').sudo()
        tiktok_config.active_tiktok_products(self)
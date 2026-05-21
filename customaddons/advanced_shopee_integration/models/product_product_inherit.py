from odoo import fields, models, api


class ProductProductInherit(models.Model):
    _inherit = 'product.product'

    need_sync_to_shoppe = fields.Boolean(string="Need Sync To Shopee")
    shopee_item_model_id = fields.Char(string='Shopee Item Model ID', readonly=0)
    shopee_item_id = fields.Char(string="Shopee Item ID", readonly=0)
    last_synced_to_shopee = fields.Datetime(string="Last Synced To Shopee", readonly=0)

    shopee_category_id = fields.Many2one(
        comodel_name='shopee.category',
        string='Shopee Category',
        ondelete='set null',
    )

    def _deactive_marketplace_product(self):
        super()._deactive_marketplace_product()
        shopee_config = self.env.ref('advanced_shopee_integration.shopee_config_data').sudo()
        shopee_config.deactivate_active_shopee_products(self, True)

    def _active_marketplace_product(self):
        super()._active_marketplace_product()
        shopee_config = self.env.ref('advanced_shopee_integration.shopee_config_data').sudo()
        shopee_config.deactivate_active_shopee_products(self, False)

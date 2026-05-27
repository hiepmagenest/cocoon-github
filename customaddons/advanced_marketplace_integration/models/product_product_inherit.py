from odoo import models, fields, api, _
from odoo.exceptions import UserError


class ProductProductInherit(models.Model):
    _inherit = 'product.product'

    api_log_ids = fields.One2many('marketplace.api.log', 'res_id', domain=[('res_model', '=', 'product.product')], string='API Logs')
    channel_ids = fields.Many2many('marketplace.channel', string='Marketplace Channels')
    product_product_mapping_ids = fields.One2many('marketplace.product.mapping', 'product_id', string='Marketplace Mappings')
    # marketplace_publish_date = fields.Datetime(string='Marketplace Publish Date', default=fields.Datetime.now)


    @api.model_create_multi
    def create(self, vals_list):
        products = super().create(vals_list)
        for product in products:
            product._sync_mappings_from_channels()
        return products

    def write(self, vals):
        res = super().write(vals)
        if 'channel_ids' in vals:
            for product in self:
                product._sync_mappings_from_channels()
        if 'active' in vals:
            # If the product is being archived, also archive the mappings
            if not vals.get('active', True):
                for product in self:
                    product._deactive_marketplace_product()
            else:
                for product in self:
                    product._active_marketplace_product()
        return res

    def _sync_mappings_from_channels(self):
        for product in self:
            current_channels = product.product_product_mapping_ids.mapped('channel_id')
            selected_channels = product.channel_ids

            channels_to_add = selected_channels - current_channels
            for channel in channels_to_add:
                self.env['marketplace.product.mapping'].create([{
                    'product_id': product.id,
                    'channel_id': channel.id,
                }])
            channels_to_remove = current_channels - selected_channels
            if channels_to_remove:
                product.product_product_mapping_ids.filtered(
                    lambda m: m.channel_id in channels_to_remove
                ).unlink()

    def _deactive_marketplace_product(self):
        pass

    def _active_marketplace_product(self):
        pass

    def button_push_all_prices(self):
        for rec in self:
            mappings = rec.product_product_mapping_ids.filtered(lambda m: m.final_price > 0)
            if not mappings:
                raise UserError(_('Không có sản phẩm nào được cấu hình giá.'))
            for mapping in mappings:
                mapping.button_push_price()

    def unlink(self):
        api_log = self.env['marketplace.api.log'].search([('res_model', '=', 'product.product'), ('res_id', 'in', self.ids)])
        api_log.write({
            'res_id': False,
            'res_model': False,
        })
        return super().unlink()
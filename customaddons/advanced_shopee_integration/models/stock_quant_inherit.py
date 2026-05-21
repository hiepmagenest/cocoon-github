from odoo import models, api, _, fields


class StockQuant(models.Model):
    _inherit = 'stock.quant'

    def write(self, vals):
        if 'reserved_quantity' in vals or 'quantity' in vals:
            shopee_channel = self.env.ref('advanced_marketplace_integration.channel_shopee').id
            for rec in self:
                if rec.location_id.usage == 'internal':
                    channel_ids = rec.product_id.channel_ids.ids
                    if shopee_channel in channel_ids:
                        rec.product_id.product_product_mapping_ids.filtered(lambda c: c.channel_id.id == shopee_channel).write({
                            'need_sync_to_shoppe': True,
                        })
        res = super().write(vals)
        return res

from odoo import models


class StockQuant(models.Model):
    _inherit = 'stock.quant'

    def write(self, vals):
        #todo sua lai cau if
        tiktok_channel = self.env.ref('advanced_marketplace_integration.channel_tiktok').id
        for rec in self:
            if rec.location_id.usage == 'internal':
                channel_ids = rec.product_id.channel_ids.ids
                if tiktok_channel in channel_ids:
                    rec.product_id.product_product_mapping_ids.filtered(
                        lambda c: c.channel_id.id == tiktok_channel).write({
                        'need_sync_to_tiktok': True,
                    })
        res = super().write(vals)
        return res

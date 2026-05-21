from odoo import fields, models, api


class ResCompany(models.Model):
    _inherit = "res.company"


    shoppe_config_id = fields.Many2one('shopee.config', compute='_compute_shoppe_config_id')

    def _compute_shoppe_config_id(self):
        pass
        for rec in self:
            rec.shoppe_config_id = self.env.ref('advanced_shopee_integration.shopee_config_data')

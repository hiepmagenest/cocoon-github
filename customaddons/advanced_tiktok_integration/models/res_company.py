from odoo import fields, models, api


class ResCompany(models.Model):
    _inherit = "res.company"

    tiktok_config_id = fields.Many2one(
        comodel_name='tiktok.config',
        compute='_compute_tiktok_config_id'
    )

    def _compute_tiktok_config_id(self):
        for rec in self:
            rec.tiktok_config_id = self.env.ref('advanced_tiktok_integration.tiktok_config_data')

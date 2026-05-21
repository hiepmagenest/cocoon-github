from odoo import models, fields, api
from odoo.exceptions import UserError


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    tiktok_url = fields.Char(
        related="company_id.tiktok_config_id.tiktok_auth_url",
        string="Tiktok URL",
        readonly=False
    )
    tiktok_service_id = fields.Char(
        related="company_id.tiktok_config_id.tiktok_service_id",
        string="Tiktok Service ID",
        readonly=False
    )
    tiktok_app_key = fields.Char(
        related="company_id.tiktok_config_id.api_key",
        string="Tiktok App Key",
        readonly=False
    )
    tiktok_app_secret = fields.Char(
        related="company_id.tiktok_config_id.api_secret",
        string="Tiktok App Secret",
        readonly=False
    )
    tiktok_percentage_of_available_inventory = fields.Integer(
        related='company_id.tiktok_config_id.percentage_of_available_inventory',
        string='Percentage (%) of available inventory synced',
        readonly=False
    )
    is_tiktok_authorization = fields.Boolean(
        string='Is Tiktok Authorization',
        compute='_compute_is_tiktok_authorization'
    )

    @api.depends('company_id.tiktok_config_id.access_token')
    def _compute_is_tiktok_authorization(self):
        for rec in self:
            rec.is_tiktok_authorization = bool(rec.company_id.tiktok_config_id.access_token)

    def authorization_to_tiktok(self):
        self.ensure_one()
        tiktok_config = self.company_id.tiktok_config_id.sudo()
        url = tiktok_config.tiktok_auth_url + f"?service_id={tiktok_config.tiktok_service_id}"
        action = {
            'type': 'ir.actions.act_url',
            'url': url,
            'target': 'new',
        }
        return action

    def test_connection_to_tiktok(self):
        tiktok_config = self.company_id.tiktok_config_id.sudo()
        if not tiktok_config.tiktok_auth_url:
            raise UserError('Missing Tiktok url.')
        if not tiktok_config.tiktok_service_id:
            raise UserError('Missing Tiktok service id.')

        result = tiktok_config._get_refresh_access_token()
        if not result:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': "Error",
                    'message': "Failed to connect to Tiktok API. Please try again!",
                    'sticky': False,
                    'type': 'danger',
                }
            }
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': "Success",
                'message': "Tiktok connected.",
                'sticky': False,
                'type': 'success',
            }
        }
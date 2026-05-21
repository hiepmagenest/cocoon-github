import datetime
import hashlib
import hmac
import json
import time
import traceback

import requests
from odoo import fields, models, api, _
from odoo.exceptions import UserError


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    shoppe_url = fields.Char(related='company_id.shoppe_config_id.host', readonly=False)
    shopee_partner_id = fields.Char(related='company_id.shoppe_config_id.api_key', readonly=False)
    shopee_tmp_partner_key = fields.Char(related='company_id.shoppe_config_id.api_secret', readonly=False)
    shoppe_percentage_of_available_inventory = fields.Integer(
        related='company_id.shoppe_config_id.percentage_of_available_inventory',
        string='Percentage (%) of available inventory synced', readonly=False)
    is_shopee_authorization = fields.Boolean(string='Is shopee authorization', compute='_compute_is_shopee_authen')

    @api.depends('company_id.shoppe_config_id.access_token')
    def _compute_is_shopee_authen(self):
        for rec in self:
            shopee_config = self.env.ref('advanced_shopee_integration.shopee_config_data').sudo()
            rec.is_shopee_authorization = True if not shopee_config.access_token else False

    def authorization_to_shopee(self):
        shopee_config = self.env.ref('advanced_shopee_integration.shopee_config_data').sudo()
        partner_id = int(shopee_config.api_key)
        tmp_partner_key = shopee_config.api_secret
        timest = int(time.time())
        host = shopee_config.host
        path = shopee_config.shopee_path_shop_auth_partner
        redirect_url = self.env['ir.config_parameter'].sudo().get_param('web.base.url') + '/shopee/authorization'
        partner_key = tmp_partner_key.encode()
        tmp_base_string = "%s%s%s" % (partner_id, path, timest)
        base_string = tmp_base_string.encode()
        sign = hmac.new(partner_key, base_string, hashlib.sha256).hexdigest()
        url = host + path + "?partner_id=%s&timestamp=%s&sign=%s&redirect=%s" % (partner_id, timest, sign, redirect_url)
        action = {
            'type': 'ir.actions.act_url',
            'url': url,
            'target': 'new',
        }
        return action


    def test_connection_shoppe(self):
        for rec in self:
            record = rec.company_id.shoppe_config_id.sudo()
            if not record.host:
                raise UserError(_('Missing Shopee url.'))
            if not record.api_key:
                raise UserError(_('Missing Shopee partner id.'))
            if not record.api_secret:
                raise UserError(_('Missing Shopee tmp partner key.'))

            refresh_token = record.refresh_token
            shop_id = int(record.shopee_shop_id)
            partner_id = int(record.api_key)
            tmp_partner_key = record.api_secret
            timest = int(time.time())
            host = record.host
            path = record.shopee_path_access_token_get
            param = {
                "shop_id": shop_id,
                "refresh_token": refresh_token,
                "partner_id": partner_id
            }
            tmp_base_string = "%s%s%s" % (partner_id, path, timest)
            base_string = tmp_base_string.encode()
            partner_key = tmp_partner_key.encode()
            sign = hmac.new(partner_key, base_string, hashlib.sha256).hexdigest()
            url = host + path + "?partner_id=%s&timestamp=%s&sign=%s" % (partner_id, timest, sign)
            headers = {"Content-Type": "application/json"}
            try:
                response = requests.post(url, json=param, headers=headers, timeout=(3, 30))
                data = json.loads(response.content)
                error = data.get('error')
                if response.status_code // 100 != 2:
                    self.env['marketplace.api.log'].sudo().log_outgoing_request(response,
                                                             detail=f'Error api shopee status code: {response.status_code}, with error: {error}',
                                                             name='Shopee refresh access token', channel='shopee')
                    return {
                        'type': 'ir.actions.client',
                        'tag': 'display_notification',
                        'params': {
                            'title': "Error",
                            'message': "Failed to connect to Shopee API. Please try authenticate again!",
                            'sticky': False,
                            'type': 'danger',
                        }
                    }
                if error:
                    self.env['marketplace.api.log'].sudo().log_outgoing_request(response,
                                                             detail=f'Error api shopee: {error}',
                                                             name='Shopee refresh access token', channel='shopee')
                    return {
                        'type': 'ir.actions.client',
                        'tag': 'display_notification',
                        'params': {
                            'title': "Error",
                            'message': "Failed to connect to Shopee API. Please try authenticate again!",
                            'sticky': False,
                            'type': 'danger',
                        }
                    }
                expires_at = datetime.datetime.now() + datetime.timedelta(seconds=data.get('expire_in'))
                record.write({
                    'access_token': data.get("access_token"),
                    'refresh_token': data.get("refresh_token"),
                    'expires_at': expires_at,
                })
                return {
                    'type': 'ir.actions.client',
                    'tag': 'display_notification',
                    'params': {
                        'title': "Success",
                        'message': "Shopee connected.",
                        'sticky': False,
                        'type': 'success',
                    }
                }
            except requests.exceptions.Timeout:
                return self.env['marketplace.api.log'].sudo().log_outgoing_request(
                    detail=f'URL: {url}',
                    name='Cannot connect to shopee sever!',
                    channel='shopee')
            except Exception as e:
                self.env['marketplace.api.log'].sudo().log_outgoing_request(python_exception=e,
                                                                python_traceback=traceback.format_exc(),
                                                                name='Shopee refresh access token', channel='shopee',
                                                                detail='Error traceback api Shopee')
                return {
                    'type': 'ir.actions.client',
                    'tag': 'display_notification',
                    'params': {
                        'title': "Error",
                        'message': "Failed to connect to Shopee API. Please try authenticate again!",
                        'sticky': False,
                        'type': 'danger',
                    }
                }
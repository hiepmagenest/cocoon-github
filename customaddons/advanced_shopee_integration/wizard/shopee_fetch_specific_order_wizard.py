import hashlib
import hmac
import time

from odoo import fields, models, api


class ShopeeFetchSpecificOrderWizard(models.TransientModel):
    _name = 'shopee.fetch.specific.order.wizard'

    name = fields.Char(string='Name')
    shopee_order_id = fields.Char(string='Shopee ID')

    def fetch_order(self):
        shopee_config = self.env.ref('advanced_shopee_integration.shopee_config_data')
        access_token = shopee_config.access_token
        shop_id = int(shopee_config.shopee_shop_id)
        partner_id = int(shopee_config.api_key)
        tmp_partner_key = shopee_config.api_secret
        timest = int(time.time())
        path = shopee_config.shopee_path_get_order_list
        host = shopee_config.host
        tmp_base_string = "%s%s%s%s%s" % (partner_id, path, timest, access_token, shop_id)
        base_string = tmp_base_string.encode()
        partner_key = tmp_partner_key.encode()
        sign = hmac.new(partner_key, base_string, hashlib.sha256).hexdigest()
        lst_orders = []
        lst_orders.extend(rec for rec in self.shopee_order_id.split(','))
        self.env['sale.order']._create_shopee_order(lst_orders, shopee_config, partner_id, access_token, shop_id, tmp_partner_key,
                                  host, False, False, True)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': "Success",
                'message': "Shopee order imported.",
                'sticky': False,
                'type': 'success',
            }
        }
import datetime
import hmac
import json
import time
import hashlib
import traceback

import requests
import werkzeug

from odoo import http
from odoo.http import request, Response, _logger

def log_request():
    try:
        request.env.cr.execute("SAVEPOINT before_logging;")
        req = request.httprequest
        api_log_val = {
            'name': '/' + req.url.replace(req.host_url, '') if req.host_url in req.url
            else req.url.split('//')[-1].split('/', 1)[-1],
            'request_method': req.method,
            'request_url': req.url,
            'request_header': json.dumps(dict(req.headers)),
            'request_body': req.data.decode(),
            'request_form': json.dumps(dict(req.form)),
            'type': 'incoming',
            'channel': 'shopee',
        }
        request.env['marketplace.api.log'].sudo().create(api_log_val)
        request.env.cr.commit()
    except AttributeError:
        pass
    except json.decoder.JSONDecodeError:
        pass
    except Exception as e:
        request.env.cr.execute("ROLLBACK TO before_logging;")
        request.env['marketplace.api.log'].sudo().create({
            'name': 'Exception while trying to log api',
            'python_exception': str(e),
            'python_traceback': traceback.format_exc(),
            'channel': 'shopee',
        })


class ShopeeAuthController(http.Controller):
    @http.route('/shopee/authorization', auth='public', csrf=False)
    def shopee_authorization(self, **kw):
        log_request()
        code = kw.get('code')
        shop_id = kw.get('shop_id')
        main_account_id = kw.get('main_account_id')
        shopee_config = request.env.ref('advanced_shopee_integration.shopee_config_data').sudo()
        if not code:
            return request.make_response(data="Auth code is required", status=200)
        if not shop_id and not main_account_id:
            return request.make_response(data="shop_id or main_account_id is required", status=400)

        if shop_id:
            try:
                shop_id = int(shop_id)
                shopee_config.shopee_shop_id = shop_id
            except TypeError:
                return request.make_response(data="Invalid shop_id, shop_id must be int", status=400)
        if main_account_id:
            try:
                main_account_id = int(main_account_id)
                shopee_config.shopee_main_account_id = main_account_id
            except TypeError:
                return request.make_response(data="Invalid main_account_id, main_account_id must be int", status=400)

        try:
            partner_id = int(shopee_config.api_key)
        except TypeError:
            return request.make_response(data="Invalid partner_id in Odoo config", status=400)
        tmp_partner_key = shopee_config.api_secret
        host = shopee_config.host
        timest = int(time.time())
        path = shopee_config.shopee_url_get_token
        param = {
            "code": code,
            "partner_id": partner_id
        }
        if shop_id:
            param['shop_id'] = shop_id
        elif main_account_id:
            param['main_account_id'] = main_account_id
        tmp_base_string = "%s%s%s" % (partner_id, path, timest)

        base_string = tmp_base_string.encode()
        partner_key = tmp_partner_key.encode()
        sign = hmac.new(partner_key, base_string, hashlib.sha256).hexdigest()

        url = host + path + "?partner_id=%s&timestamp=%s&sign=%s" % (partner_id, timest, sign)
        headers = {"Content-Type": "application/json"}
        try:
            response = requests.post(url, json=param, headers=headers)
            if response.status_code // 100 != 2:
                request.env['marketplace.api.log'].sudo().log_outgoing_request(response,
                                                         detail=f'Error api shopee status code: {response.status_code}',
                                                         name='Shopee get access token', channel='shopee')
                return request.make_response(f"Error api shopee status code: {response.status_code}", status=500)
            data = json.loads(response.content)
            expires_at = datetime.datetime.now() + datetime.timedelta(seconds=data.get('expire_in'))
            shopee_config.write({
                'access_token': data.get("access_token"),
                'refresh_token': data.get("refresh_token"),
                'expires_at': expires_at,
            })
            if not shop_id:
                shop_id_list = data.get('shop_id_list')
                if 0 < len(shop_id_list):
                    shopee_config.shopee_shop_id = shop_id_list[0]

            url_home = request.env['ir.config_parameter'].sudo().get_param('web.base.url')
            return werkzeug.utils.redirect(url_home)
        except Exception as e:
            request.env['marketplace.api.log'].sudo().log_outgoing_request(response, python_exception=e,
                                                            python_traceback=traceback.format_exc(),
                                                            name='Shopee get access token', channel='shopee',
                                                            detail='Error traceback api Shopee')
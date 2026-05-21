import datetime
import traceback

import requests
import werkzeug
from datetime import datetime, timedelta

# from custom_addons.odoo_popular.utils import make_response_and_log
from odoo import http
from odoo.http import request



class TiktokAuthController(http.Controller):
    @http.route('/tiktok/authorization', auth='public', csrf=False, method=['GET'])
    def tiktok_authorization(self, **kw):
        code = kw.get('code')
        tiktok_config = request.env.ref('advanced_tiktok_integration.tiktok_config_data').sudo()
        if not code:
            return request.make_response(data="Auth code is required", status=200)

        app_key = tiktok_config.api_key
        app_secret = tiktok_config.api_secret
        auth_code = code
        grant_type = "authorized_code"

        param = {
            "app_key": app_key,
            "app_secret": app_secret,
            "auth_code": auth_code,
            "grant_type": grant_type,
        }

        url = tiktok_config.tiktok_get_token_url
        headers = {"Content-Type": "application/json"}
        try:
            response = requests.get(url=url, params=param, headers=headers)
            if response.status_code //100 !=2:
                tiktok_config._log(response,
                                   detail=f'Error api tiktok status code: {response.status_code}',
                                   name='Tiktok get access token')
            data = response.json().get('data')
            if not data or response.json().get("message").lower() != "success":
                tiktok_config._log(response,
                                   detail=f'Error api tiktok with none data',
                                   name='Tiktok get access token')

            access_token_expire_in = datetime.fromtimestamp(data.get('access_token_expire_in'))
            refresh_token_expire_in = datetime.fromtimestamp(data.get('refresh_token_expire_in'))

            tiktok_config.write({
                'access_token': data.get('access_token'),
                'refresh_token': data.get('refresh_token'),
                'expires_at': access_token_expire_in,
                'tiktok_refresh_token_expire_in': refresh_token_expire_in,
                'tiktok_open_id': data.get('open_id'),
            })
            url_home = request.env['ir.config_parameter'].sudo().get_param('web.base.url')
            return werkzeug.utils.redirect(url_home)
        except Exception as e:
            tiktok_config._log(response, python_exception=e,
                               python_traceback=traceback.format_exc(),
                               name='Tiktok get access token',
                               detail='Error traceback api Tiktok')

import datetime
import logging
import traceback
from odoo import http
from odoo.http import request
import json

_logger = logging.getLogger(__name__)


class AuthController(http.Controller):
    @http.route('/marketplace/webhook', auth='public', csrf=False, methods=['GET', 'POST'])
    def marketplace_webhook(self, **kw):
        _logger.info("Marketplace webhook received | params: %s", kw)
        try:
            body = request.httprequest.get_data()
            data = json.loads(body)
            if not body:
                _logger.warning("Marketplace webhook received with empty body | params: %s", kw)
            else:
                # request.env['marketplace.api.log'].sudo().create({
                #     'name': 'marketplace.api.log',
                #     'request_method': request.httprequest.method,
                #     # 'request_headers': str(request.httprequest.headers),
                #     'request_body': body.decode('utf-8') if body else 'N/A',
                #     # 'request_params': str(kw) if kw else 'N/A',
                # })
                request.env['ir.logging'].sudo().create({
                    'type': 'server',
                    'name': 'marketplace_webhook',
                    'path': 'marketplace_webhook',
                    'line': 'line',
                    'func': 'marketplace_webhook',
                    'message': str(kw) if kw else '',
                })
            return request.make_response('OK', status=200)
        except Exception as e:
            _logger.error("Marketplace log error: %s\n%s", e, traceback.format_exc())
            return request.make_response("Internal Server Error", status=500)


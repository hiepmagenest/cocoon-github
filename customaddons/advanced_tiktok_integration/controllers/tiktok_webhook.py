import json
import traceback

# from custom_addons.odoo_popular.utils import make_response_and_log
from odoo import http
from odoo.http import request

def make_response_and_log(data, headers=None, cookies=None, status=200, python_exception=None, python_traceback=None):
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
            'response_status': status,
            'response_header': headers,
            'response_cookies': cookies,
            'response_body': data,
            'type': 'incoming',
            'channel': 'tiktok',
            'python_exception': python_exception,
            'python_traceback': python_traceback,
        }
        request.env['marketplace.api.log'].sudo().create(api_log_val)
    except AttributeError:
        pass
    except json.decoder.JSONDecodeError:
        pass
    except Exception as e:
        request.env.cr.execute("ROLLBACK TO before_logging;")
        request.env['marketplace.api.log'].sudo().create({
            'name': 'Exception while trying to log api',
            'channel': 'tiktok',
            'python_exception': str(e),
            'python_traceback': traceback.format_exc(),
        })
    return request.make_response(data, headers, cookies, status)

class TiktokController(http.Controller):
    @http.route('/tiktok/webhook/', auth='public', methods=['POST', 'GET'], csrf=False, type='http', cors="*")
    def process_tiktok_webhook(self, **kwargs):
        try:
            data = json.loads(request.httprequest.data)
            if not isinstance(data, dict):
                return make_response_and_log(headers=[('Content-Type', 'application/json')], status=200, data=json.dumps({'msg': 'Invalid Json format'}))
            request.env['tiktok.webhook.queue'].sudo().create({
                'data': data,
                'channel': 'tiktok',
            })
        except json.decoder.JSONDecodeError:
            return make_response_and_log(headers=[('Content-Type', 'application/json')], status=200, data=json.dumps({'msg': 'Invalid Json format'}))
        response = make_response_and_log(headers=[('Content-Type', 'application/json')], data=json.dumps(data), status=200)
        return response
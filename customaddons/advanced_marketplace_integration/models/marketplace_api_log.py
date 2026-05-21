import datetime
import json
import traceback
import requests
from typing import Union

from odoo import models, fields, api


class MarketplaceApiLog(models.Model):
    _name = 'marketplace.api.log'
    _description = 'Marketplace API Log'
    _order = 'create_date desc'


    name = fields.Char(string='Name')
    detail = fields.Text()
    channel = fields.Char(string='Channel')
    request_method = fields.Char()
    request_url = fields.Char()
    request_header = fields.Char()
    request_body = fields.Char()
    request_body_formated = fields.Text(compute='_compute_request_body_formated', store=True)
    request_form = fields.Char()
    response_status = fields.Char()
    response_header = fields.Char()
    response_cookies = fields.Char()
    response_body = fields.Char()
    python_exception = fields.Char()
    python_traceback = fields.Text()
    type = fields.Selection([
        ('incoming', 'Incoming API call'),
        ('outgoing', 'Outgoing API call'),
    ])
    res_model = fields.Char()
    res_id = fields.Many2oneReference(model_field='res_model', string="Record")
    decoded = fields.Boolean()

    @api.depends('request_body')
    def _compute_request_body_formated(self):
        for record in self:
            try:
                formatted = json.dumps(json.loads(record.request_body), indent=4)
            except Exception:
                formatted = record.request_body
            record.request_body_formated = formatted

    @api.model
    def log_outgoing_request(self, response: requests.Response = None,
                             name: str = None, detail: str = None, record=None,
                             channel: str = None,
                             python_exception: Union[str, Exception] = None,
                             python_traceback=None):
        """Create a new outgoing API log entry."""
        if name is None:
            if response is not None:
                name = response.request.url
            else:
                name = ''
        api_log_val = {
            'name': name,
            'detail': detail,
            'type': 'outgoing',
            'channel': channel,
            'python_exception': str(python_exception) if python_exception else None,
            'python_traceback': python_traceback or '\n'.join(traceback.format_stack()),
        }
        if response is not None:
            api_log_val.update({
                'request_method': response.request.method,
                'request_url': response.request.url,
                'request_header': json.dumps(dict(response.request.headers)),
                'request_body': response.request.body,
                'request_form': response.request.body,
                'response_status': response.status_code,
                'response_header': str(response.headers),
                'response_cookies': json.dumps(dict(response.cookies)),
                'response_body': response.text,
            })
        if record:
            api_log_val.update({
                'res_model': record._name,
                'res_id': record.id,
            })
        result = self.sudo().create(api_log_val)
        return result

    def _cron_auto_unlink_api_log(self):
        """Unlink all api log older than 30 days when total logs exceed 10000."""
        total_logs = self.sudo().search_count([])
        if total_logs > 10000:
            self.sudo().search([('create_date', '<', fields.Datetime.now() - datetime.timedelta(days=30))]).unlink()
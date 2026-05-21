import json

from odoo import models, fields, api
import ast


class ShopeeWebhookQueue(models.Model):
    _name = 'shopee.webhook.queue'
    _inherit = ['marketplace.webhook.queue']
    _description = 'shopee Webhook Queue'

    def _cron_process_webhook_queue(self):
        super()._cron_process_webhook_queue()
        shopee_queue_ids = self.sudo().search(
            [('queue_status', '=', 'pending'), ('channel', '=', 'shopee')],
            order='create_date asc'
        )





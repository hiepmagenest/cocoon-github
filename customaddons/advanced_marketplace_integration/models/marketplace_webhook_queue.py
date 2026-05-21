import json

from odoo import models, fields, api


class MarketplaceWebhookQueue(models.Model):
    _name = 'marketplace.webhook.queue'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _description = 'Marketplace Webhook Queue'

    data = fields.Char(string='Data')
    channel = fields.Selection(
        selection=[
            ('lazada', 'Lazada'),
            ('shopee', 'Shopee'),
            ('amazon', 'Amazon'),
            ('tiktok', 'TikTok'),
            ('shopify', 'Shopify')
        ],
    )
    queue_status = fields.Selection(
        selection=[
            ('pending', 'Pending'),
            ('completed', 'Completed'),
            ('failed', 'Failed')
        ],
        string='Queue Status',
        default='pending',
        tracking=True
    )
    data_formatted = fields.Text(
        string='Data Formatted',
        compute='_compute_data_formatted',
        store=True
    )

    @api.depends('data')
    def _compute_data_formatted(self):
        for record in self:
            try:
                data = json.loads(record.data)
                record.data_formatted = json.dumps(data, indent=4, ensure_ascii=False)
            except json.JSONDecodeError:
                record.data_formatted = record.data  # Fallback to raw data if JSON decoding fails

    def _cron_process_webhook_queue(self):
        pass

    def action_retry(self):
        self.queue_status = 'pending'





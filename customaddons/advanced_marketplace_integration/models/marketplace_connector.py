from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class MarketplaceConnector(models.Model):
    _name = 'marketplace.connector'
    _description = 'Marketplace Connector'
    _inherit = ['mail.thread', 'mail.activity.mixin']

    name = fields.Char(string='Name', required=True)
    channel = fields.Selection(
        selection=[('lazada', 'Lazada'), ('shopee', 'Shopee'), ('amazon', 'Amazon'), ('tiktok', 'TikTok'), ('shopify', 'Shopify')],
        string='Channel',
        required=True,
    )
    active = fields.Boolean(default=True)
    # Connection
    host = fields.Char(string='Host URL')
    api_key = fields.Char(string='API Key')
    api_secret = fields.Char(string='API Secret')
    callback_url = fields.Char(string='Callback URL')
    # Token
    access_token = fields.Char(string='Access Token')
    refresh_token = fields.Char(string='Refresh Token')
    expires_at = fields.Datetime(string='Token Expires At')
    # Inventory
    percentage_of_available_inventory = fields.Integer(
        string='Percentage (%) of available inventory',
        default=100,
    )
    # State
    state = fields.Selection(
        [('draft', 'Draft'), ('connected', 'Connected'), ('error', 'Error')],
        string='Status',
        default='draft',
        tracking=True,
        compute='_compute_state',
        store=True,
    )

    @api.depends('access_token', 'refresh_token', 'expires_at')
    def _compute_state(self):
        for rec in self:
            if rec.access_token and rec.refresh_token and rec.expires_at and rec.expires_at > fields.Datetime.now():
                rec.state = 'connected'
            else:
                rec.state = 'draft'

    @api.constrains('percentage_of_available_inventory')
    def _constraint_percentage(self):
        for rec in self:
            if rec.percentage_of_available_inventory < 0 or rec.percentage_of_available_inventory > 100:
                raise ValidationError(_("Invalid percentage of available quantity"))

    def action_test_connection(self):
        pass

    def action_authorize(self):
        pass

    def action_refresh_token(self):
        pass

    def action_get_order_wizard(self):
        pass

    def action_update_product_quantity(self):
        pass

    def action_sync_orders(self):
        pass

    def action_update_order_status(self):
        pass

    def action_sync_categories(self):
        pass

    # ------------------------------------------------------------------
    # Batch order hooks — override in platform-specific connectors
    # ------------------------------------------------------------------

    def confirm_order_shipping(self, order):
        """Confirm/ship the order on the marketplace. Returns True on success."""
        return False

    def fetch_shipping_label(self, order):
        """Download the shipping label for the order. Returns PDF bytes or False."""
        return False

    def _log(self, response=None, name=None, detail=None, record=None,
             python_exception=None, python_traceback=None):
        """Shortcut to create a marketplace API log for this connector's channel."""
        return self.env['marketplace.api.log'].log_outgoing_request(
            response=response,
            name=name,
            detail=detail,
            record=record,
            channel=self.channel,
            python_exception=python_exception,
            python_traceback=python_traceback,
        )
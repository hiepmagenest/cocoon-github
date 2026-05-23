from odoo import models, fields


class GetOrderDetails(models.TransientModel):
    _name = "get.order.details"
    _description = "Get Order Details"

    list_ids = fields.Char(
        string="List IDs",
        help="List of order IDs separated by commas. Example: 123,456,789",
    )

    def button_get_order_details(self):
        self.ensure_one()
        tiktok_config = self.env.ref('advanced_tiktok_integration.tiktok_config_data').sudo()
        if not self.list_ids:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': "Error",
                    'message': "List IDs is required",
                    'sticky': False,
                    'type': 'danger',
                }
            }
        order_ids = self.list_ids.split(",")
        order_ids = [order_id.strip() for order_id in order_ids]
        return tiktok_config.get_order_detail(order_ids)



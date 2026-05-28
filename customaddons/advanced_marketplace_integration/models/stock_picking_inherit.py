from odoo import models, fields, api


class StockPickingInherit(models.Model):
    _inherit = 'stock.picking'

    attachment_id_awb = fields.Many2one(
        comodel_name='ir.attachment',
        string='AWB Attachment',
    )
    label_qty = fields.Integer(
        string='Number of Labels',
        help='Number of labels to print for this transfer',
    )

    @api.model
    def _get_fields_stock_barcode(self):
        return super()._get_fields_stock_barcode() + ['sale_id']

    @staticmethod
    def _awb_notification(message, notif_type='danger', title=None, sticky=False):
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': title or ('Error' if notif_type == 'danger' else 'Success'),
                'message': message,
                'type': notif_type,
                'sticky': sticky,
            },
        }
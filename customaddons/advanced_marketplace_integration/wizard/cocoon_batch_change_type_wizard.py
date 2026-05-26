# -*- coding: utf-8 -*-
from odoo import api, fields, models, _


class CocoonBatchChangeTypeWizard(models.TransientModel):
    _name = 'cocoon.batch.change.type.wizard'
    _description = 'Batch Order Change Type Wizard'

    batch_id = fields.Many2one('cocoon.batch.order', string='Batch Order', required=True, readonly=True)
    current_type = fields.Selection(related='batch_id.order_type', string='Loại hiện tại', readonly=True)
    new_type = fields.Selection(
        selection=[
            ("shipping", "Giao hàng"),
            ("return", "Hoàn hàng")
        ],
        string='Loại mới',
        required=True,
        readonly=True
    )
    warning_message = fields.Html(
        string='Cảnh báo',
        readonly=True,
        default=lambda self: _(
            '<p style="color: red; font-weight: bold;">⚠️ Thay đổi loại biên bản sẽ xóa toàn bộ:</p>'
            '<ul>'
            '<li>Đơn hàng đã scan</li>'
            '<li>Sản phẩm hoàn đã ghi nhận</li>'
            '</ul>'
            '<p>Bạn có chắc muốn tiếp tục không?</p>'
        )
    )

    def action_confirm(self):
        """Confirm and change the order type, clearing all data"""
        self.ensure_one()

        # Clear all return products and orders
        self.batch_id.cocoon_return_product_ids.unlink()
        self.batch_id.write({'order_ids': [(5, 0, 0)]})  # Command 5: unlink all

        # Change order_type
        self.batch_id.order_type = self.new_type

        # Update batch_type based on new order_type
        if self.new_type == "shipping":
            self.batch_id.batch_type = "same"
        elif self.new_type == "return":
            self.batch_id.batch_type = "none"

        return {'type': 'ir.actions.act_window_close'}

    def action_cancel(self):
        """Cancel and close the wizard"""
        return {'type': 'ir.actions.act_window_close'}
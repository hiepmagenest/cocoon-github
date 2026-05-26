import json

from odoo import models, fields, api
import ast

TIKTOK_WEBHOOK_TYPE = {
    1: "ORDER_STATUS_CHANGE",
    3: "RECIPIENT_ADDRESS_UPDATE",
    12: "RETURN_STATUS_CHANGE"
}

class TiktokWebhookQueue(models.Model):
    _name = 'tiktok.webhook.queue'
    _inherit = ['marketplace.webhook.queue']
    _description = 'Tiktok Webhook Queue'

    def _cron_process_webhook_queue(self):
        super()._cron_process_webhook_queue()
        tiktok_queue_ids = self.sudo().search(
            [('queue_status', '=', 'pending'), ('channel', '=', 'tiktok')],
            order='create_date asc'
        )
        for queue in tiktok_queue_ids:
            # Process tiktok webhook queue here

            dict_data = ast.literal_eval(queue.data_formatted)
            tiktok_type = dict_data.get("type")
            if TIKTOK_WEBHOOK_TYPE.get(tiktok_type) == "ORDER_STATUS_CHANGE":
                result = self._update_tiktok_order_status(dict_data)

                if not result.get("status"):
                    queue.queue_status = 'failed'
                    queue.message_post(body=f'{result.get("message")}',
                                       author_id=self.env.ref('base.user_root').sudo().partner_id.id)
                    continue

            # if TIKTOK_WEBHOOK_TYPE.get(tiktok_type) == "RETURN_STATUS_CHANGE":
            #     data = dict_data.get("data")
            #     if not data:
            #         continue
            #     return_type = data.get("return_type")
            #     return_status = data.get("return_status")
            #
            #     update_result = self._update_tiktok_return_status(dict_data)
            #     queue.message_post(body=f'{update_result.get("message")}',
            #                        author_id=self.env.ref('base.user_root').sudo().partner_id.id)
            #
            #     if return_type == "RETURN_AND_REFUND":
            #         if return_status in ["AWAITING_BUYER_SHIP"]:
            #             result = self._create_return_order(dict_data)
            #             if not result.get("status"):
            #                 queue.queue_status = 'failed'
            #                 queue.message_post(body=f'{result.get("message")}',
            #                                    author_id=self.env.ref('base.user_root').sudo().partner_id.id)
            #                 continue
            #         if return_status in ["RETURN_OR_REFUND_REQUEST_SUCCESS"]:
            #             result = self._validate_picking_in(dict_data)
            #             if not result.get("status"):
            #                 queue.queue_status = 'failed'
            #                 queue.message_post(body=f'{result.get("message")}',
            #                                    author_id=self.env.ref('base.user_root').sudo().partner_id.id)
            #                 continue
            #
            # queue.queue_status = 'completed'
            # queue.message_post(
            #     body=f'Tiktok webhook processed with data: {queue.data_formatted}',
            #     author_id=self.env.ref('base.user_root').sudo().partner_id.id)

    def _update_tiktok_order_status(self, dict_data):
        data = dict_data.get("data")
        if not data:
            return {"status": False, "message": "Data is not available"}

        order_status = data.get("order_status")
        if not order_status or order_status in ['UNPAID', 'ON_HOLD']:
            return {"status": False, "message": "Order status is not available"}
        format_status = order_status.lower()

        tiktok_order_id = data.get("order_id")
        # Odoo not fetch unpaid or on_hold order from tiktok
        odoo_order = self.env['sale.order'].sudo().search([('name', '=', tiktok_order_id)], limit=1)
        if not odoo_order:
            return {"status": False, "message": f"Order {tiktok_order_id} not found"}

        odoo_order.tiktok_order_status = format_status
        if format_status == "awaiting_shipment" and odoo_order.state not in ["sale", "cancel"]:
            odoo_order.action_confirm()
        if format_status in ["cancel", "cancelled"] and odoo_order.state != "cancel":
            odoo_order._cancel_order_and_create_picking_return(odoo_order)
        return {"status": True, "message": "Order status updated successfully"}

    def _create_return_order(self, dict_data):
        tiktok_config = self.env.ref('advanced_tiktok_integration.tiktok_config_data').sudo()
        data = dict_data.get("data")
        return_id = data.get("return_id")
        order_id = data.get("order_id")
        pass
        # exist_return = self.env["purchase.order"].search([("tiktok_return_id", "=", return_id)])
        # if exist_return:
        #     return {"status": False, "message": "Return Order exists!"}
        #
        # result = tiktok_config.get_return_order(return_id)
        # if not result:
        #     return {"status": False, "message": "Get return order from Tiktok Failed"}
        #
        # # TODO: Handle create PO
        # return_order = result.get("return_orders")[0] if result.get("return_orders") else None
        # if not return_order:
        #     return {"status": False, "message": "Missing return order"}
        #
        # return_line_items = return_order.get("return_line_items")
        # if not return_line_items:
        #     return {"status": False, "message": "Missing return line items"}
        #
        # create_data = self._prepare_return_order_data(order_id, return_line_items)
        # if not create_data:
        #     return {"status": False, "message": "Prepare data for purchase order failed"}
        # create_data.update({
        #     "name": return_id,
        #     "tiktok_return_id": return_id,
        #     "tiktok_order_id": order_id,
        #     "tiktok_return_status": data.get("return_status")
        # })
        # order = self.env["purchase.order"].create([create_data])
        # order.button_confirm()
        # return {"status": True, "message": "Create return order successfully"}

    def _prepare_return_order_data(self, order_id, return_line_items):
        original_order = self.env["sale.order"].sudo().search([("name", "=", order_id)], limit=1)
        if not original_order:
            return False
        original_warehouse = original_order.warehouse_id
        if not original_warehouse.in_type_id:
            return False
        create_data = {
            "partner_id": self.env.ref("advanced_tiktok_integration.tiktok_customer").id,
            "original_order_id": original_order.id,
            "channel_id": self.env.ref("advanced_marketplace_integration.channel_tiktok").id,
            "picking_type_id": original_warehouse.in_type_id.id,
        }
        order_line = []
        return_skus = list({line.get("sku_id") for line in return_line_items if line.get("sku_id")})
        return_products = self.env["product.product"].search([("tiktok_sku_id", "in", return_skus)])
        sku_product_dict = {
            p.tiktok_sku_id: p.id for p in return_products
        }
        refund_total_product_dict = {
            line.get("sku_id"): line.get("refund_amount").get("refund_total") for line in return_line_items if line.get("sku_id")
        }
        for line in return_line_items:
            product_id = sku_product_dict.get(line.get("sku_id"))
            if not product_id:
                continue
            refund_total = refund_total_product_dict.get(line.get("sku_id"), 0)
            order_line.append((0, 0, {
                "product_id": product_id,
                "product_qty": 1,
                "price_unit": refund_total,
            }))

        create_data["order_line"] = order_line
        return create_data

    def _validate_picking_in(self, dict_data):
        data = dict_data.get("data")
        return_id = data.get("return_id")

        # return_order = self.env["purchase.order"].search([("tiktok_return_id", "=", return_id)])
        # if not return_order:
        #     return {"status": False, "message": "Missing Purchase Order!"}
        #
        # for picking in return_order.picking_ids:
        #     picking.button_validate()

        return {"status": True, "message": "Complete Picking In!"}

    def _update_tiktok_return_status(self, dict_data):
        data = dict_data.get("data")
        return_id = data.get("return_id")
        return_status = data.get("return_status")

        # return_order = self.env["purchase.order"].search([("tiktok_return_id", "=", return_id)])
        # if not return_order:
        #     return {"status": False, "message": "Missing Purchase Order!"}
        #
        # return_order.tiktok_return_status = return_status
        return {"status": True, "message": "Return status updated!"}




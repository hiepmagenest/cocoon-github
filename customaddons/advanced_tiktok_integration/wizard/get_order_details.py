import time
import traceback

import requests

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
            return self._return_message_failed("List IDs is required")
        order_ids = self.list_ids.split(",")
        order_ids = [int(order_id) for order_id in order_ids]
        return self._get_order_detail(tiktok_config, order_ids)

    def _get_order_detail(self, tiktok_config, order_ids):
        """
        Fetch detailed order info for one or more TikTok order IDs.
        :param tiktok_config: TikTok config record with API info
        :param order_ids: list of TikTok order ID strings
        """
        self.ensure_one()

        headers = {
            "Content-Type": "application/json",
            "x-tts-access-token": tiktok_config.access_token,
        }

        params = {
            "app_key": tiktok_config.api_key,
            "timestamp": int(time.time()),
            "access_token": tiktok_config.access_token,
            "ids": ",".join(map(str, order_ids)),
            "shop_cipher": tiktok_config.tiktok_shop_cipher,
        }

        # build sign
        request_option = {
            "qs": params,
            "uri": tiktok_config.tiktok_order_detail_path,
            "headers": headers,
            "body": {},  # GET → no body
        }

        sign = tiktok_config.generate_sign(
            request_option=request_option,
            app_secret=tiktok_config.api_secret,
        )
        params["sign"] = sign

        url = tiktok_config.host + tiktok_config.tiktok_order_detail_path

        try:
            response = requests.get(url=url, params=params, headers=headers, timeout=30)

            # if not success
            if response.status_code // 100 != 2:
                tiktok_config._log(
                    response,
                    detail=f"TikTok get order detail failed, status: {response.status_code}",
                    name="Get Order Detail",
                )
                return self._return_message_failed("Get order detail failed")

            result = response.json()

            if result.get("message", "").lower() != "success":
                tiktok_config._log(
                    response,
                    detail=f"Get order detail error: {result}",
                    name="Get Order Detail",
                )
                return self._return_message_failed("Get order detail failed")

            # log success
            tiktok_config._log(
                response,
                detail="Get order detail successfully",
                name="Get Order Detail",
            )
            data = response.json().get('data')
            if not data or response.json().get("message").lower() != "success":
                self._log(response,
                          detail=f'Error api tiktok with none data',
                          name='Get order list failed')
                return False
            self.env['tiktok.config']._tiktok_order_handler(data)

            result = self._update_order_status(result.get("data"))
            # TODO: Log missing orders
            if result:
                tiktok_config._log(
                    response,
                    detail=f"Missing orders: \n{result}",
                    name="Get Order Detail",
                )
                return self._return_message_failed  ("Get order detail failed")

            tiktok_config._log(
                response,
                detail="Get order detail successfully",
                name="Get Order Detail",
            )

            # return the data part
            return self._return_message_success("Get order detail successfully")

        except Exception as e:
            tiktok_config._log(
                python_exception=e,
                python_traceback=traceback.format_exc(),
                name="Get Order Detail Exception",
                detail="Exception calling TikTok order detail",
            )
            return self._return_message_failed("Exception calling TikTok order detail")

    def _update_order_status(self, data):
        missing_orders = []
        orders = data.get("orders")
        for order_data in orders:
            order_data_id = order_data.get("id")
            order = self.env["sale.order"].search([("name", "=", order_data_id)])
            if order:
                format_status = order_data.get("status").lower()
                if format_status == "awaiting_shipment" and order.state not in ["sale", "cancel"]:
                    order.action_confirm()
                if format_status in ["cancel", "cancelled"] and order.state != "cancel":
                    order._cancel_order_and_create_picking_return(order)
                order.tiktok_order_status = format_status
            else:
                missing_orders.append(order_data_id)
        message = "\n".join(f"Order: {order_id}" for order_id in missing_orders)
        return message or None

    def _return_message_failed(self, message):
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': "Error",
                'message': message,
                'sticky': False,
                'type': 'danger',
            }
        }

    def _return_message_success(self, message):
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': "Success",
                'message': message,
                'sticky': False,
                    'type': 'success',
            }
        }



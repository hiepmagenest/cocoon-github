import time
import traceback
from datetime import datetime

import requests

from odoo import models, fields, api


class TiktokWebhookConfig(models.TransientModel):
    _name = "tiktok.webhook.config"
    _description = "Tiktok Webhook Config"

    type = fields.Selection(
        selection=[
            ('get_webhook', 'Get Webhook'),
            ('update_webhook', 'Update webhook'),
            ('delete_webhook', 'Delete webhook')
        ],
        string='Webhook Type'
    )
    event_type = fields.Selection(
        selection=[
            ('ORDER_STATUS_CHANGE', 'Order Status Update'),
            ('RECIPIENT_ADDRESS_UPDATE', 'Recipient Address Update'),
            ('PRODUCT_STATUS_CHANGE', 'Product Status Change'),
            ('PRODUCT_CREATION', 'Product Creation'),
            ('PRODUCT_INFORMATION_CHANGE', 'Product Information Change'),
            ('RETURN_STATUS_CHANGE', 'Return Status Change')
        ],
        string='Event Type'
    )
    list_get_webhook = fields.Html(
        string='List Webhook',
        readonly=True,
    )

    @api.onchange("type")
    def _onchange_type(self):
        if self.type != "get_webhook":
            self.list_get_webhook = False

    def webhook_config(self):
        self.ensure_one()
        tiktok_config = self.env.ref('advanced_tiktok_integration.tiktok_config_data').sudo()
        if self.type == "update_webhook":
            return self._update_webhook(tiktok_config)
        elif self.type == "get_webhook":
            return self._get_webhook(tiktok_config)
        elif self.type == "delete_webhook":
            return self._delete_webhook(tiktok_config)
        return None

    def _update_webhook(self, tiktok_config):
        headers = {
            "Content-Type": "application/json",
            "x-tts-access-token": f"{tiktok_config.access_token}",
        }
        params = {
            "app_key": tiktok_config.api_key,
            "timestamp": int(time.time()),
            "shop_cipher": tiktok_config.tiktok_shop_cipher,
        }
        base_url = self.env['ir.config_parameter'].sudo().get_param('web.base.url')
        body = {
            "address": base_url + tiktok_config.webhook_address,
            "event_type": self.event_type,
        }
        request_option = {
            "qs": params,
            "uri": tiktok_config.tiktok_webhook_path,
            "headers": headers,
            "body": body,
        }
        sign = tiktok_config.generate_sign(
            request_option=request_option,
            app_secret=tiktok_config.api_secret,
        )
        params["sign"] = sign
        url = tiktok_config.host + tiktok_config.tiktok_webhook_path
        try:
            response = requests.put(url=url, params=params, headers=headers, json=body)
            if response.status_code // 100 != 2:
                tiktok_config._log(response,
                                   detail=f'Error api tiktok status code: {response.status_code}',
                                   name='Update webhook')

            data = response.json().get('data')
            if not data or response.json().get("message").lower() != "success":
                tiktok_config._log(response,
                                   detail=f'Error api tiktok',
                                   name='Update webhook')

            tiktok_config._log(response,
                               detail=f'Update webhook successfully',
                               name='Update webhook')
            return self._return_message_success("Update webhook successfully")

        except Exception as e:
            tiktok_config._log(python_exception=e,
                               python_traceback=traceback.format_exc(),
                               name='Update webhook failed',
                               detail='Error traceback api Tiktok')
            return self._return_message_failed("Update webhook failed")

    def _get_webhook(self, tiktok_config):
        self.ensure_one()

        headers = {
            "Content-Type": "application/json",
            "x-tts-access-token": tiktok_config.access_token,
        }

        params = {
            "app_key": tiktok_config.api_key,
            "timestamp": int(time.time()),
            "shop_cipher": tiktok_config.tiktok_shop_cipher,
        }

        request_option = {
            "qs": params,
            "uri": tiktok_config.tiktok_webhook_path,
            "headers": headers,
            "body": {},
        }

        sign = tiktok_config.generate_sign(
            request_option=request_option,
            app_secret=tiktok_config.api_secret,
        )
        params["sign"] = sign

        url = tiktok_config.host + tiktok_config.tiktok_webhook_path

        try:
            response = requests.get(url=url, params=params, headers=headers)
            result = response.json()

            if response.status_code // 100 != 2 or result.get("message", "").lower() != "success":
                self.list_get_webhook = (
                    "<p style='color:red;'>Failed to fetch webhook</p>"
                    f"<pre>{result}</pre>"
                )
                return self._return_message_failed("Failed to fetch webhook")

            webhooks = result.get("data", {}).get("webhooks", [])

            if not webhooks:
                self.list_get_webhook = "<p>No webhook configured</p>"
                return self._return_message_failed("No webhook configured")

            # ---- build HTML table ----
            rows = ""
            for wh in webhooks:
                rows += f"""
                    <tr>
                        <td>{wh.get('event_type')}</td>
                        <td>{wh.get('address')}</td>
                    </tr>
                """

            html = f"""
                <table class="table table-bordered">
                    <thead>
                        <tr>
                            <th style="width: 30%;">Event Type</th>
                            <th style="width: 70%;">Webhook Address</th>
                        </tr>
                    </thead>
                    <tbody>
                        {rows}
                    </tbody>
                </table>
            """

            self.list_get_webhook = html

            tiktok_config._log(
                response,
                detail="Get webhook successfully",
                name="Get webhook",
            )

            return {
                'type': 'ir.actions.act_window',
                'res_model': 'tiktok.webhook.config',
                'view_mode': 'form',
                'res_id': self.id,
                'target': 'new',
            }
        except Exception as e:
            self.list_get_webhook = (
                "<p style='color:red;'>Exception while fetching webhook</p>"
            )
            tiktok_config._log(
                python_exception=e,
                python_traceback=traceback.format_exc(),
                name="Get webhook failed",
                detail="Exception TikTok get webhook",
            )
            return self._return_message_failed("Exception while fetching webhook")

    def _delete_webhook(self, tiktok_config):
        headers = {
            "Content-Type": "application/json",
            "x-tts-access-token": tiktok_config.access_token,
        }

        params = {
            "app_key": tiktok_config.api_key,
            "timestamp": int(time.time()),
            "shop_cipher": tiktok_config.tiktok_shop_cipher,
        }

        body = {
            "event_type": self.event_type,
        }

        request_option = {
            "qs": params,
            "uri": tiktok_config.tiktok_webhook_path,
            "headers": headers,
            "body": body,
        }

        sign = tiktok_config.generate_sign(
            request_option=request_option,
            app_secret=tiktok_config.api_secret,
        )
        params["sign"] = sign

        url = tiktok_config.host + tiktok_config.tiktok_webhook_path

        try:
            response = requests.delete(
                url=url,
                params=params,
                headers=headers,
                json=body,
            )

            if response.status_code // 100 != 2:
                tiktok_config._log(
                    response,
                    detail=f"Error TikTok DELETE webhook, status: {response.status_code}",
                    name="Delete webhook",
                )
                return self._return_message_failed("Delete webhook failed")

            result = response.json()
            if result.get("message", "").lower() != "success":
                tiktok_config._log(
                    response,
                    detail=f"Delete webhook failed: {result}",
                    name="Delete webhook",
                )
                return self._return_message_failed("Delete webhook failed")

            tiktok_config._log(
                response,
                detail="Delete webhook successfully",
                name="Delete webhook",
            )
            return self._return_message_success("Delete webhook successfully")

        except Exception as e:
            tiktok_config._log(
                python_exception=e,
                python_traceback=traceback.format_exc(),
                name="Delete webhook failed",
                detail="Exception when calling TikTok delete webhook",
            )
            return self._return_message_failed("Exception when calling TikTok delete webhook")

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

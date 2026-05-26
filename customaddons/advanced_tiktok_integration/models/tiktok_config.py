import hashlib
import hmac
import json
import time
from datetime import datetime, timedelta
import traceback
from urllib.parse import urlparse

import pytz
import requests

from odoo import models, fields, api
from odoo.exceptions import ValidationError


class TiktokConfig(models.Model):
    _name = "tiktok.config"
    _description = "Tiktok Configuration"
    _inherit = ['marketplace.connector']

    channel = fields.Selection(default='tiktok')

    tiktok_url = fields.Char(
        string="Tiktok URL"
    )
    tiktok_auth_url = fields.Char(
        string="Tiktok Auth URL"
    )
    tiktok_service_id = fields.Char(
        string='Tiktok Service ID'
    )
    tiktok_auth_code = fields.Char(
        string='Tiktok Auth Code'
    )

    # Token
    tiktok_get_token_url = fields.Char(
        string='Get Token URL'
    )
    tiktok_refresh_token_url = fields.Char(
        string='Refresh Token URL'
    )
    tiktok_refresh_token_expire_in = fields.Datetime(
        string='Refresh Token Expire in'
    )
    tiktok_open_id = fields.Char(
        string='Tiktok Open ID'
    )

    # Shop
    tiktok_shop_id = fields.Char(
        string='Tiktok Shop ID'
    )
    tiktok_shop_name = fields.Char(
        string='Tiktok Shop Name'
    )
    tiktok_shop_cipher = fields.Char(
        string='Tiktok Shop Cipher'
    )
    tiktok_shop_code = fields.Char(
        string='Tiktok Shop Code'
    )
    tiktok_shop_url = fields.Char(
        string='Shop URL'
    )
    tiktok_shop_auth_path = fields.Char(
        string='Tiktok Shop Authorized Path'
    )
    #fullfilment
    tiktok_ship_package_path = fields.Char(string='Tiktok ship package path')
    tiktok_batch_ship_package_path = fields.Char(string='Tiktok batch ship package path')
    tiktok_shipping_document_path = fields.Char(string='Tiktok shipping document path')
    #product
    tiktok_path_product_update_stock = fields.Char(string='Tiktok product update inventory path')
    tiktok_deactive_product_path = fields.Char(
        string='Tiktok Deactive Product Path'
    )
    tiktok_active_product_path = fields.Char(
        string='Tiktok Active Product Path'
    )

    # Order
    tiktok_order_list_path = fields.Char(
        string='Tiktok Order List Path'
    )
    tiktok_get_order_from = fields.Datetime(
        string='Get Order From'
    )
    tiktok_get_order_to = fields.Datetime(
        string='Get Order To'
    )
    tiktok_page_size = fields.Integer(
        string="Page Size"
    )
    tiktok_page_token = fields.Char(
        string='Page Token'
    )
    tiktok_order_detail_path = fields.Char(
        string='Tiktok Order Detail Path'
    )

    # Webhook
    tiktok_webhook_path = fields.Char(
        string='Tiktok Webhook Path'
    )
    webhook_address = fields.Char(
        string='Webhook Address'
    )

    # Return Order
    tiktok_search_return_order_path = fields.Char(
        string="Search Return Order Path"
    )

    #price
    tiktok_update_price_path = fields.Char(string='Tiktok Update Price Path')


    # Category
    tiktok_get_category_path = fields.Char(
        string='Tiktok Get Category Path'
    )

    @api.depends("access_token", "refresh_token")
    def _compute_state(self):
        for rec in self:
            if (rec.access_token and rec.refresh_token and
                    (rec.expires_at > datetime.now() and rec.tiktok_refresh_token_expire_in > datetime.now())):
                rec.state = 'connected'
            else:
                rec.state = 'draft'

    def action_test_connection(self):
        super().action_test_connection()
        if self.channel != "tiktok":
            return None
        if self._get_refresh_access_token():
            return self._return_message_success("Connect successfully")
        else:
            return self._return_message_failed("Connect failed")

    def action_authorize(self):
        super().action_authorize()
        if self.channel != "tiktok":
            return None
        return self.authorization_to_tiktok()

    def action_refresh_token(self):
        super().action_refresh_token()
        if self.channel != "tiktok":
            return None
        return self._get_refresh_access_token()

    def action_get_order_wizard(self):
        super().action_get_order_wizard()
        if self.channel != "tiktok":
            return None
        return self.action_get_order_detail()

    def action_update_product_quantity(self):
        super().action_update_product_quantity()
        if self.channel != "tiktok":
            return None
        return self.action_update_inventory_to_tiktok()

    def action_sync_orders(self):
        super().action_sync_orders()
        if self.channel != "tiktok":
            return None
        return self.get_order_list()

    # def action_update_order_status(self):
    #     super().action_update_order_status()
    #     return self.action_process_queue()

    def action_sync_categories(self):
        super().action_sync_categories()
        if self.channel != "tiktok":
            return None
        data = self.sync_tiktok_categories()
        if not data:
            return self._return_message_failed("Failed to sync categories from Tiktok. Check log for more details.")
        TiktokCategory = self.env['tiktok.category'].sudo()
        result = TiktokCategory.sync_category_from_marketplace(data)
        if not result:
            return self._return_message_failed("Failed to sync categories from Tiktok")
        return self._return_message_success("Categories synced successfully from Tiktok.")

    def generate_sign(self, request_option, app_secret):
        """
        Generate HMAC-SHA256 signature
        :param request_option: Request options dictionary containing qs (query params), uri (path), headers, body etc.
        :param app_secret: Secret key for signing
        :return: Hexadecimal signature string
        """
        # Step 1: Extract and filter query parameters, exclude "access_token" and "sign", sort alphabetically
        params = request_option.get('qs', {})
        exclude_keys = ["access_token", "sign"]
        sorted_params = [
            {"key": key, "value": params[key]}
            for key in sorted(params.keys())
            if key not in exclude_keys
        ]

        # Step 2: Concatenate parameters in {key}{value} format
        param_string = ''.join([f"{item['key']}{item['value']}" for item in sorted_params])
        sign_string = param_string

        # Step 3: Append API request path to the signature string
        uri = request_option.get('uri', '')
        pathname = urlparse(uri).path if uri else ''
        sign_string = f"{pathname}{param_string}"

        # Step 4: If not multipart/form-data and request body exists, append JSON-serialized body
        content_type = request_option.get('headers', {}).get('content-type', '')
        body = request_option.get('body', {})
        if content_type != 'multipart/form-data' and body:
            body_str = json.dumps(body)  # JSON serialization ensures consistency
            sign_string += body_str

            # Step 5: Wrap signature string with app_secret
        wrapped_string = f"{app_secret}{sign_string}{app_secret}"

        # Step 6: Encode using HMAC-SHA256 and generate hexadecimal signature
        hmac_obj = hmac.new(
            app_secret.encode('utf-8'),
            wrapped_string.encode('utf-8'),
            hashlib.sha256
        )
        sign = hmac_obj.hexdigest()
        return sign

    def authorization_to_tiktok(self):
        tiktok_config = self.env.ref('advanced_tiktok_integration.tiktok_config_data').sudo()
        url = tiktok_config.tiktok_auth_url + f"?service_id={tiktok_config.tiktok_service_id}"
        action = {
            'type': 'ir.actions.act_url',
            'url': url,
            'target': 'new',
        }
        return action

    def authorization_for_shop(self):
        self.ensure_one()
        tiktok_config = self.env.ref('advanced_tiktok_integration.tiktok_config_data').sudo()
        return tiktok_config.authorize_shop()

    def authorize_shop(self):
        headers = {
            "Content-Type": "application/json",
            "x-tts-access-token": f"{self.access_token}",
        }
        timestamp = int(time.time())
        params = {
            "app_key": self.api_key,
            "timestamp": timestamp,
        }
        request_option = {
            "qs": params,
            "uri": self.tiktok_shop_auth_path,
            "headers": headers,
            "body": {},
        }

        sign = self.generate_sign(
            request_option=request_option,
            app_secret=self.api_secret,
        )
        params["sign"] = sign
        url = self.host + self.tiktok_shop_auth_path
        try:
            response = requests.get(url=url, params=params, headers=headers)
            if response.status_code // 100 != 2:
                self._log(response,
                         detail=f'Error api tiktok status code: {response.status_code}',
                         name='Tiktok authorize shop')

            data = response.json().get('data')
            if not data or response.json().get("message").lower() != "success":
                self._log(response,
                         detail=f'Error api tiktok with none data',
                         name='Tiktok authorize shop')
                return self._return_message_failed("Error api tiktok with code: {}".format(data.get("code")))
            # TODO: Change to Multi-shop if needed
            shop_data = data.get("shops")[0]
            self.write({
                'tiktok_shop_id': shop_data.get('id'),
                'tiktok_shop_name': shop_data.get('name'),
                'tiktok_shop_cipher': shop_data.get('cipher'),
                'tiktok_shop_code': shop_data.get('code'),
            })
            return self._return_message_success("Shop authorized successfully.")
        except Exception as e:
            self._log(response, python_exception=e,
                     python_traceback=traceback.format_exc(),
                     name='Tiktok authorize shop',
                     detail='Error traceback api Tiktok')
            return self._return_message_failed("Error api tiktok authorize shop. Check log for more detail")
        except requests.exceptions.Timeout:
            self._log(
                detail=f'URL: {url}',
                name='Cannot connect to Tiktok sever!',
                )
            return self._return_message_failed("Cannot connect to Tiktok sever: Timeout!")

    def action_webhook_config(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'tiktok.webhook.config',
            'name': 'Tiktok Webhook Config',
            'view_mode': 'form',
            'target': 'new',
        }

    def action_get_order_detail(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'get.order.details',
            'name': 'Get Order Detail',
            'view_mode': 'form',
            'target': 'new',
        }

    def get_order_list(self):
        CRON_TIME_LIMIT = 12 * 60
        start_time = time.perf_counter()
        # tz = 'Asia/Singapore'
        tz = 'Asia/Ho_Chi_Minh'

        # datetime_now: time start to run cron
        datetime_now = datetime.now(pytz.timezone(tz)).replace(second=0, microsecond=0)

        tiktok_config = self.env.ref('advanced_tiktok_integration.tiktok_config_data').sudo()
        access_token = tiktok_config.access_token
        headers = {
            "Content-Type": "application/json",
            "x-tts-access-token": f"{access_token}",
        }
        if not tiktok_config.tiktok_shop_cipher:
            return self._log(python_traceback=traceback.format_exc(),
                            name='Get order list failed',
                            detail='Missing shop cipher')

        if not tiktok_config.tiktok_get_order_from and not tiktok_config.tiktok_get_order_to:
            update_time_ge = datetime_now - timedelta(minutes=30)
            update_time_lt = datetime_now
        else:
            update_time_ge = fields.Datetime.context_timestamp(self.with_context(tz=tz), tiktok_config.tiktok_get_order_from)
            update_time_lt = fields.Datetime.context_timestamp(self.with_context(tz=tz), tiktok_config.tiktok_get_order_to)

        params = {
            "app_key": tiktok_config.api_key,
            "page_size": tiktok_config.tiktok_page_size,
            "sort_order": "DESC",
            "sort_field": "create_time",
            "shop_cipher": tiktok_config.tiktok_shop_cipher,
        }

        url = tiktok_config.host + tiktok_config.tiktok_order_list_path

        try:
            while datetime_now > update_time_ge:
                next_page_token = tiktok_config.tiktok_page_token or False
                if next_page_token:
                    params["page_token"] = next_page_token
                timestamp = int(time.time())
                params["timestamp"] = timestamp
                body = {
                    "update_time_ge": int(update_time_ge.timestamp()),
                    "update_time_lt": int(update_time_lt.timestamp()),
                    "order_status": "AWAITING_SHIPMENT",
                }
                request_option = {
                    "qs": params,
                    "uri": tiktok_config.tiktok_order_list_path,
                    "headers": headers,
                    "body": body,
                }
                sign = tiktok_config.generate_sign(
                    request_option=request_option,
                    app_secret=tiktok_config.api_secret,
                )
                params["sign"] = sign

                response = tiktok_config._call_api_order_list(url, params, headers, body)
                if not response:
                    return False

                response_json = response.json()
                next_page_token = response_json.get("data").get("next_page_token")
                while next_page_token:
                    if time.perf_counter() - start_time >= CRON_TIME_LIMIT:
                        tiktok_config.write({
                            "tiktok_get_order_from": fields.Datetime.to_datetime(
                                update_time_ge.astimezone(pytz.UTC).replace(tzinfo=None)),
                            "tiktok_get_order_to": fields.Datetime.to_datetime(
                                update_time_lt.astimezone(pytz.UTC).replace(tzinfo=None)),
                            "tiktok_page_token": next_page_token,
                        })
                        self._log(
                            detail=f'Cron Sync Orders Run Exceed Time Limit',
                            name='Cron Sync Orders Exceed Time Limit',
                        )
                        self.env.cr.commit()
                        return False
                    params.update({
                        "page_token": next_page_token,
                        "timestamp": int(time.time())
                    })
                    request_option.update({
                        "qs": params
                    })
                    sign = tiktok_config.generate_sign(
                        request_option=request_option,
                        app_secret=tiktok_config.api_secret,
                    )
                    params["sign"] = sign

                    response = tiktok_config._call_api_order_list(url, params, headers, body)
                    if not response:
                        return False
                    response_json = response.json()
                    next_page_token = response_json.get("data").get("next_page_token")

                time_delta = (datetime_now - update_time_lt).total_seconds()
                if time_delta > 0:
                    update_time_ge = update_time_lt
                    update_time_lt = update_time_lt + timedelta(seconds=time_delta)
                    tiktok_config.write({
                        "tiktok_get_order_from": fields.Datetime.to_datetime(update_time_ge.astimezone(pytz.UTC).replace(tzinfo=None)),
                        "tiktok_get_order_to": fields.Datetime.to_datetime(update_time_lt.astimezone(pytz.UTC).replace(tzinfo=None)),
                        "tiktok_page_token": next_page_token if next_page_token else False,
                    })
                    self.env.cr.commit()
                else:
                    update_time_ge = update_time_lt + timedelta(minutes=-15)
                    update_time_lt = update_time_lt + timedelta(minutes=15)
                    tiktok_config.write({
                        "tiktok_get_order_from": fields.Datetime.to_datetime(update_time_ge.astimezone(pytz.UTC).replace(tzinfo=None)),
                        "tiktok_get_order_to": fields.Datetime.to_datetime(update_time_lt.astimezone(pytz.UTC).replace(tzinfo=None)),
                        "tiktok_page_token": False,
                    })
                    self.env.cr.commit()
                    break
            self._log(
                detail=f'Cron Sync Orders Run Successfully',
                name='Cron Sync Orders Run Successfully',
            )
        except Exception as e:
            self._log(python_exception=e,
                     python_traceback=traceback.format_exc(),
                     name='Get order list failed',
                     detail='Error traceback api Tiktok')
        except requests.exceptions.Timeout:
            self._log(detail=f'URL: {url}',
                     name='Cannot connect to Tiktok sever!',
                     )

    def _call_api_order_list(self, url, params, headers, body):
        response = requests.post(url=url, params=params, headers=headers, json=body)
        if response.status_code // 100 != 2:
            self._log(response,
                     detail=f'Error api tiktok status code: {response.status_code}',
                     name='Get order list failed')
            return False
        data = response.json().get('data')
        if not data or response.json().get("message").lower() != "success":
            self._log(response,
                     detail=f'Error api tiktok with none data',
                     name='Get order list failed')
            return False

        # Create marketplace shipping if not exists
        orders = data.get('orders', [])
        self._create_marketplace_shipping_from_orders(orders)

        self._tiktok_order_handler(data)
        self._log(response,
                 detail=f'Sync Orders Successfully',
                 name='Sync Orders Successfully')
        self.env.cr.commit()
        return response

    def _tiktok_order_handler(self, data):
        orders = data.get('orders')
        if not orders:
            return None
        order_ids = [order.get("id") for order in orders]
        # Check if order is already in database
        existing_orders = self.env['sale.order'].search([('name', 'in', order_ids)])
        new_orders = [order for order in orders if
                      order.get("id") not in existing_orders.mapped("name") and order.get("status") == "AWAITING_SHIPMENT"] if existing_orders else orders
        # if not new_orders:
        #     message = "\n".join([f"Order: {order.name}" for order in existing_orders])
        #     return self.env['marketplace.api.log'].sudo().log_outgoing_request(
        #         detail=f'{message}',
        #         name='Tiktok Orders have existed in Odoo',
        #         channel='tiktok')
        self._create_new_orders(new_orders)

        if existing_orders:
            map_status = {
                order.get("id"): order.get("status") for order in orders
            }
            self._update_status_orders(existing_orders, map_status)

    def _create_marketplace_shipping_from_orders(self, orders):
        """
        Create marketplace shipping records from TikTok orders if they don't exist.
        :param orders: list of order dictionaries from TikTok API
        """
        if not orders:
            return

        MarketplaceShipping = self.env['marketplace.shipping'].sudo()
        shipping_providers = {}

        # Collect unique shipping providers from orders
        for order in orders:
            shipping_provider_id = order.get('shipping_provider_id')
            shipping_provider_name = order.get('shipping_provider')

            if shipping_provider_id and shipping_provider_name:
                if shipping_provider_id not in shipping_providers:
                    shipping_providers[shipping_provider_id] = shipping_provider_name

        # Check existing shipping providers
        existing_providers = MarketplaceShipping.search([
            ('tiktok_shipping_provider_id', 'in', list(shipping_providers.keys()))
        ])
        existing_provider_ids = set(existing_providers.mapped('tiktok_shipping_provider_id'))

        # Create new shipping providers
        new_providers = []
        for provider_id, provider_name in shipping_providers.items():
            if provider_id not in existing_provider_ids:
                new_providers.append({
                    'name': provider_name,
                    'tiktok_shipping_provider_id': provider_id,
                })

        if new_providers:
            created = MarketplaceShipping.create(new_providers)
            self._log(
                detail=f"Created {len(created)} new marketplace shipping providers:\n" +
                       "\n".join([f"- {p['name']} (ID: {p['tiktok_shipping_provider_id']})" for p in new_providers]),
                name='Create Marketplace Shipping Providers',
            )

    def get_order_detail(self, order_ids):
        """
        Fetch detailed order info for one or more TikTok order IDs.
        :param order_ids: list of TikTok order ID strings
        :return: dict with success/error message
        """
        headers = {
            "Content-Type": "application/json",
            "x-tts-access-token": self.access_token,
        }

        params = {
            "app_key": self.api_key,
            "timestamp": int(time.time()),
            "access_token": self.access_token,
            "ids": ",".join(map(str, order_ids)),
            "shop_cipher": self.tiktok_shop_cipher,
        }

        # build sign
        request_option = {
            "qs": params,
            "uri": self.tiktok_order_detail_path,
            "headers": headers,
            "body": {},  # GET → no body
        }

        sign = self.generate_sign(
            request_option=request_option,
            app_secret=self.api_secret,
        )
        params["sign"] = sign

        url = self.host + self.tiktok_order_detail_path

        try:
            response = requests.get(url=url, params=params, headers=headers, timeout=30)

            # if not success
            if response.status_code // 100 != 2:
                self._log(
                    response,
                    detail=f"TikTok get order detail failed, status: {response.status_code}",
                    name="Get Order Detail",
                )
                return self._return_message_failed("Get order detail failed")

            result = response.json()

            if result.get("message", "").lower() != "success":
                self._log(
                    response,
                    detail=f"Get order detail error: {result}",
                    name="Get Order Detail",
                )
                return self._return_message_failed("Get order detail failed")

            # log success
            self._log(
                response,
                detail="Get order detail successfully",
                name="Get Order Detail",
            )

            data = result.get('data')
            if not data:
                self._log(
                    response,
                    detail='Error api tiktok with none data',
                    name='Get order detail failed'
                )
                return self._return_message_failed("Get order detail failed")

            # Create marketplace shipping if not exists
            self._create_marketplace_shipping_from_orders(data.get('orders', []))

            # Handle the order data
            self._tiktok_order_handler(data)

            self._log(
                response,
                detail="Get order detail successfully",
                name="Get Order Detail",
            )

            return self._return_message_success("Get order detail successfully")

        except Exception as e:
            self._log(
                python_exception=e,
                python_traceback=traceback.format_exc(),
                name="Get Order Detail Exception",
                detail="Exception calling TikTok order detail",
            )
            return self._return_message_failed("Exception calling TikTok order detail")

    def _create_new_orders(self, new_orders):
        create_data = []
        tiktok_customer = self.env.ref("advanced_tiktok_integration.tiktok_customer")
        if not tiktok_customer:
            return self._log(
                detail=f'Tiktok Customer not found',
                name='Tiktok Customer not found!',
            )

        default_shipping_fee_product = self.env.ref('advanced_tiktok_integration.default_tiktok_shipping_fee_product')
        default_unknown_product = self.env.ref('advanced_tiktok_integration.default_tiktok_unknown_product')
        for order in new_orders:
            line_data = []
            missing_product = []
            for line in order.get("line_items"):
                domain = []
                if line.get("seller_sku"):
                    domain.append(('barcode', '=', line.get("seller_sku")))
                elif line.get("sku_id"):
                    domain.append(('tiktok_sku_id', '=', line.get("sku_id")))
                mapping_product = self.env['product.product'].search(domain)

                is_missing = not mapping_product or len(mapping_product) > 1
                if is_missing:
                    missing_product.append({
                        "product_name": line.get("product_name"),
                        "tiktok_product_id": line.get("product_id"),
                        "tiktok_sku_id": line.get("sku_id"),
                    })

                line_data.append((0, 0, {
                    "product_id": mapping_product.id if not is_missing else default_unknown_product.id,
                    'name': line.get("product_name"),
                    "product_uom_qty": 1,
                    "price_unit": (line.get("sale_price") or 0) if not is_missing else 0,
                    "tiktok_line_item_id": line.get("id"),
                    "tiktok_display_status": line.get("display_status"),
                    "tiktok_package_id": line.get("package_id"),
                    "tiktok_package_status": line.get("package_status"),
                    "tiktok_platform_discount": line.get("platform_discount"),
                    "tiktok_seller_discount": line.get("seller_discount"),
                    "tiktok_tracking_number": line.get("tracking_number")
                }))
            payment = order.get("payment", {}) or {}

            # Add line shipping_fee
            line_data.append((0, 0, {
                'product_id': default_shipping_fee_product.id,
                'product_uom_qty': 1,
                'price_unit': float(payment.get("shipping_fee", 0))
            }))

            package_ids = order.get("packages")

            data = {
                "name": order.get("id"),
                "partner_id": tiktok_customer.id,
                "channel_id": self.env.ref('advanced_marketplace_integration.channel_tiktok').id,
                "channel_create_date": datetime.fromtimestamp(order.get("create_time")) if order.get("create_time") else False,
                "tiktok_order_status": (order.get("status") or "").lower(),
                "customer_name": order.get("recipient_address").get("name") if order.get("recipient_address") else False,
                "state": "draft",
                "order_line": line_data,
                "tiktok_tracking_number": (order.get("tracking_number") or "").lower(),
                "tiktok_package_id": package_ids[0].get("id") if len(package_ids) == 1 else False,
                # ────────────── TikTok Payment ──────────────
                "tiktok_sub_total": float(payment.get("sub_total", 0)),
                "tiktok_shipping_fee": float(payment.get("shipping_fee", 0)),
                "tiktok_seller_discount": float(payment.get("seller_discount", 0)),
                "tiktok_platform_discount": float(payment.get("platform_discount", 0)),
                "tiktok_payment_platform_discount": float(payment.get("payment_platform_discount", 0)),
                "tiktok_payment_discount_service_fee": float(payment.get("payment_discount_service_fee", 0)),
                "tiktok_total_amount": float(payment.get("total_amount", 0)),
                "tiktok_original_total_product_price": float(payment.get("original_total_product_price", 0)),
                "tiktok_original_shipping_fee": float(payment.get("original_shipping_fee", 0)),
                "tiktok_shipping_fee_seller_discount": float(payment.get("shipping_fee_seller_discount", 0)),
                "tiktok_shipping_fee_platform_discount": float(payment.get("shipping_fee_platform_discount", 0)),
                "tiktok_shipping_fee_cofunded_discount": float(payment.get("shipping_fee_cofunded_discount", 0)),
                "tiktok_tax": float(payment.get("tax", 0)),
                "tiktok_small_order_fee": float(payment.get("small_order_fee", 0)),
                "tiktok_shipping_fee_tax": float(payment.get("shipping_fee_tax", 0)),
                "tiktok_product_tax": float(payment.get("product_tax", 0)),
                "tiktok_retail_delivery_fee": float(payment.get("retail_delivery_fee", 0)),
                "tiktok_buyer_service_fee": float(payment.get("buyer_service_fee", 0)),
                "tiktok_handling_fee": float(payment.get("handling_fee", 0)),
                "tiktok_shipping_insurance_fee": float(payment.get("shipping_insurance_fee", 0)),
                "tiktok_item_insurance_fee": float(payment.get("item_insurance_fee", 0)),
                "tiktok_item_insurance_tax": float(payment.get("item_insurance_tax", 0)),
                "order_missing": "\n".join([
                    f"Product: {p['product_name']} | TikTok ID: {p['tiktok_product_id']} | SKU: {p['tiktok_sku_id']}"
                    for p in missing_product
                ]) if missing_product else False,
            }
            create_data.append(data)
        if create_data:
            created_orders = self.env['sale.order'].sudo().create(create_data)

            # Link marketplace shipping to created orders
            MarketplaceShipping = self.env['marketplace.shipping'].sudo()
            for i, order in enumerate(created_orders):
                tiktok_order = new_orders[i]
                shipping_provider_id = tiktok_order.get('shipping_provider_id')

                if shipping_provider_id:
                    # Find the marketplace shipping record
                    marketplace_shipping = MarketplaceShipping.search([
                        ('tiktok_shipping_provider_id', '=', shipping_provider_id)
                    ], limit=1)

                    if marketplace_shipping:
                        order.marketplace_shipping_id = marketplace_shipping.id

            order_details = []
            for order in created_orders:
                if not order.order_missing:
                    order.action_confirm()
                    order_details.append(f"Order: {order.name}")
                else:
                    self._log(
                        detail=f'Order {order.name} missing product mapping:\n{order.order_missing}',
                        name='Missing product mapping!',
                    )
            message = "\n".join(order_details)
            self._log(
                detail=f'{message}',
                name='Tiktok order created successfully',
            )
        return True

    def _update_status_orders(self, existing_orders, map_status):
        order_details = []
        for order in existing_orders:
            old_status = order.tiktok_order_status
            order_status = map_status.get(order.name)
            if not order_status or order_status in ['UNPAID', 'ON_HOLD']:
                continue
            format_status = order_status.lower()

            order.tiktok_order_status = format_status
            if format_status == "awaiting_shipment" and order.state not in ["sale", "cancel"] and not order.order_missing:
                order.action_confirm()
            if format_status in ["cancel", "cancelled"] and order.state != "cancel":
                order._cancel_order_and_create_picking_return(order)
            order_details.append(f"Order: {order.name} - From: {old_status} - To: {order_status}")
        message = "\n".join(order_details)
        self._log(
            detail=f'{message}',
            name='Tiktok order created successfully',
            )

    @api.model
    def _cron_get_order_list(self):
        tiktok_config = self.env.ref('advanced_tiktok_integration.tiktok_config_data').sudo()
        tiktok_config.get_order_list()

    @api.model
    def _cron_refresh_access_token(self):
        tiktok_config = self.env.ref('advanced_tiktok_integration.tiktok_config_data').sudo()
        tiktok_config._get_refresh_access_token()

    def _get_refresh_access_token(self):
        app_key = self.api_key
        app_secret = self.api_secret
        refresh_token = self.refresh_token
        grant_type = "refresh_token"

        param = {
            "app_key": app_key,
            "app_secret": app_secret,
            "refresh_token": refresh_token,
            "grant_type": grant_type,
        }

        url = self.tiktok_refresh_token_url
        headers = {"Content-Type": "application/json"}
        try:
            response = requests.get(url=url, params=param, headers=headers)
            if response.status_code // 100 != 2:
                self._log(response,
                         detail=f'Error api tiktok status code: {response.status_code}',
                         name='Tiktok get access token')
                return False

            data = response.json().get('data')
            if not data or response.json().get("message").lower() != "success":
                self._log(response,
                         detail=f'Error api tiktok with none data',
                         name='Tiktok get access token')
                return False

            access_token_expire_in = datetime.fromtimestamp(data.get('access_token_expire_in'))
            refresh_token_expire_in = datetime.fromtimestamp(data.get('refresh_token_expire_in'))

            self.write({
                'access_token': data.get('access_token'),
                'refresh_token': data.get('refresh_token'),
                'expires_at': access_token_expire_in,
                'tiktok_refresh_token_expire_in': refresh_token_expire_in,
                'tiktok_open_id': data.get('open_id'),
            })
            return True
        except Exception as e:
            self._log(python_exception=e,
                     python_traceback=traceback.format_exc(),
                     name='Tiktok get access token',
                     detail='Error traceback api Tiktok')
            return False
        except requests.exceptions.Timeout:
            self._log(
                detail=f'URL: {url}',
                name='Cannot connect to Tiktok sever!',
                )
            return False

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

    def action_update_inventory_to_tiktok(self):
        self._cron_update_product_inventory_quantites_to_tiktok()

    def _cron_update_product_inventory_quantites_to_tiktok(self, **kwargs):
        CRON_TIME_LIMIT = 40
        start_time = time.perf_counter()
        tiktok_config = self.env.ref('advanced_tiktok_integration.tiktok_config_data').sudo()
        percentage_of_available_inventory = tiktok_config.percentage_of_available_inventory
        lst_product_last_update_null = self.env['marketplace.product.mapping'].sudo().search(
            [('need_sync_to_tiktok', '=', True), ('tiktok_item_id', '!=', False),
             ('tiktok_sku_id', '!=', False), ('last_synced_to_tiktok', '=', False),
             # k day ton free gift va digital
             ('tiktok_update_inventory_count', '<', 3)
        ])
        lst_product_last_update_not_null = self.env['marketplace.product.mapping'].sudo().search(
            [('need_sync_to_tiktok', '=', True), ('tiktok_item_id', '!=', False),
             # k day ton free gift va digital
             ('last_synced_to_tiktok', '!=', False), ('tiktok_sku_id', '!=', False),
             ('tiktok_update_inventory_count', '<', 3)
             ],
        order='last_synced_to_tiktok')
        lst_product = lst_product_last_update_null | lst_product_last_update_not_null
        lst_error = []
        lst_product_updated = []
        for product in lst_product:
            product_variants = product.product_id
            if time.perf_counter() - start_time >= CRON_TIME_LIMIT:
                if lst_error:
                    detail = f'List {len(lst_error)} products error:\n' + '\n'.join(lst_error)
                    self._log(detail=detail,
                             name='tiktok update product inventory quantities',
                             )
                if lst_product_updated:
                    detail = f'List {len(lst_product_updated)} products inventory quantities updated!\n' + '\n'.join(
                        str(item) for item in lst_product_updated)
                    self._log(detail=detail,
                             name='Successfully updated product tiktok inventory quantities',
                             )
                self.env.cr.commit()
                return None
            # todo cac sp co cung id khac nhau model id dung chung payload dc
            tiktok_warehouse = self.env.ref('advanced_marketplace_integration.warehouse_tiktok').sudo()
            stock_quant = self.env['stock.quant'].sudo().search([
                ('product_id.tiktok_item_id', '=', product.tiktok_item_id),
                ('product_id.tiktok_sku_id', '=', product.tiktok_sku_id),
                ('location_id.warehouse_id', '=', tiktok_warehouse.id),
                ('product_id', '=', product_variants.id),
                ("location_id.usage", "=", "internal"),
                ("on_hand", "=", True)
            ])
            total_available_qty = int(sum(quant.available_quantity for quant in stock_quant))
            # total_available_qty = int(total_available_qty * percentage_of_available_inventory // 100)
            # /product/202309/products/{product_id}/inventory/update
            uri = tiktok_config.tiktok_path_product_update_stock.format(product_id=product.tiktok_item_id)
            host = tiktok_config.host
            params = {
                "app_key": tiktok_config.api_key,
                "shop_cipher": tiktok_config.tiktok_shop_cipher,
                "shop_id": tiktok_config.tiktok_shop_id,
                "timestamp": str(int(time.time())),
                "version": "202309"
            }
            headers = {
                'Content-Type': 'application/json',
                'x-tts-access-token': tiktok_config.access_token,
            }
            body = {
                "skus": [
                    {
                        "id": product.tiktok_sku_id,
                        "inventory": [
                            {
                                "quantity": total_available_qty
                            }
                        ]
                    }
                ]
            }
            request_option = {
                "qs": params,
                "uri": uri,
                "headers": headers,
                "body": body,
            }
            sign = tiktok_config.generate_sign(request_option=request_option, app_secret=tiktok_config.api_secret)
            params["sign"] = sign
            url = host + uri
            payload = json.dumps(body)
            try:
                response = requests.request("POST", url, headers=headers, data=payload, params=params, timeout=(3, 30))
                # print(response.text)
                data = json.loads(response.content)
                self.env.cr.execute("""
                    UPDATE marketplace_product_mapping
                    SET last_synced_to_tiktok = %s
                    WHERE id = %s
                """, (datetime.now(), product.id))
                self.env.cr.commit()
                error = data.get('error')
                if response.status_code // 100 != 2:
                    self._log(response,
                             detail=f'Error api tiktok status code: {response.status_code} with error: {error}',
                             name='tiktok update product inventory quantities',
                             record=product_variants,
                             )
                    product.tiktok_update_inventory_count += 1
                    continue
                response_data = response.json()
                if response_data.get('code') != 0:
                    self._log(response,
                             detail=f'Error api TikTok response data: {response_data}, from product: {product_variants.name}',
                             name='tiktok update product inventory quantities',
                             record=product_variants,
                             )
                    product.tiktok_update_inventory_count += 1
                    continue
                self._log(response,
                         detail=f'Successfully updated product inventory quantities to TikTok for product {product_variants.name}: {total_available_qty}',
                         name='tiktok update product inventory quantities',
                         record=product_variants,
                         )

                lst_product_updated.append(product.barcode)
                product.tiktok_update_inventory_count = 0
                self.env.cr.execute("""
                    UPDATE marketplace_product_mapping
                    SET need_sync_to_tiktok = %s
                    WHERE id = %s
                """, (False, product.id))
                self.env.cr.commit()
            except requests.exceptions.Timeout:
                return self._log(detail=f'URL: {url}',
                                name='Cannot connect to tiktok sever!',
                                )
            except Exception as e:
                self._log(python_exception=e,
                         python_traceback=traceback.format_exc(),
                         name='tiktok update product inventory quantities',
                         detail='Error traceback api tiktok')
                break

        if lst_error:
            detail = f'List {len(lst_error)} products error:\n' + '\n'.join(lst_error)
            self._log(
                detail=detail,
                name='Tiktok update product inventory quantities',
            )
        if lst_product_updated:
            detail = f'List {len(lst_product_updated)} products inventory quantities updated!\n' + '\n'.join(
                str(item) for item in lst_product_updated)
            self._log(
                detail=detail,
                name='Successfully updated product tiktok inventory quantities',
            )

    # === DEACTIVE PRODUCTS ON TIKTOK ===
    def deactivate_tiktok_products(self, products):
        uri = self.tiktok_deactive_product_path
        host = self.host
        headers = {
            'Content-Type': 'application/json',
            'x-tts-access-token': self.access_token,
        }

        # Filter products that have a tiktok_item_id and split into batches of 20
        invalid_products = [p for p in products if not p.tiktok_item_id]
        if invalid_products:
            detail = 'Products missing TikTok item ID (skipped):\n' + '\n'.join(
                f'ID={p.id}, barcode={p.barcode}' for p in invalid_products
            )
            self._log(detail=detail, name='tiktok deactivate product')
        product_ids = [product.tiktok_item_id for product in products if product.tiktok_item_id]
        batch_size = 20
        batches = [product_ids[i:i + batch_size] for i in range(0, len(product_ids), batch_size)]

        all_success = True
        for batch in batches:
            params = {
                "app_key": self.api_key,
                "shop_cipher": self.tiktok_shop_cipher,
                "timestamp": str(int(time.time())),
            }
            body = {"product_ids": batch}
            request_option = {
                "qs": params,
                "uri": uri,
                "headers": headers,
                "body": body,
            }
            sign = self.generate_sign(request_option=request_option, app_secret=self.api_secret)
            params["sign"] = sign

            url = host + uri
            payload = json.dumps(body)
            try:
                response = requests.request("POST", url, headers=headers, data=payload, params=params, timeout=(3, 30))
                data = json.loads(response.content)
                error = data.get('error')
                if response.status_code // 100 != 2:
                    self._log(response,
                              detail=f'Error api tiktok status code: {response.status_code} with error: {error}',
                              name='tiktok deactivate product',
                              )
                    all_success = False
                    continue
                response_data = response.json()
                if response_data.get('code') != 0:
                    self._log(response,
                              detail=f'Error api TikTok response data: {response_data}, from product',
                              name='tiktok deactivate product',
                              )
                    all_success = False
                    continue
                self._log(response,
                          detail=f'Successfully deactivated {len(batch)} product(s) on TikTok',
                          name='tiktok deactivate product',
                          )
            except requests.exceptions.Timeout:
                self._log(detail=f'URL: {url}',
                          name='Cannot connect to tiktok sever!',
                          )
                all_success = False
            except Exception as e:
                self._log(python_exception=e,
                          name='Tiktok deactivate product',
                          detail='Error traceback api tiktok')
                all_success = False

        return all_success

    # === ACTIVE PRODUCTS ON TIKTOK ===
    def active_tiktok_products(self, products):
        uri = self.tiktok_active_product_path
        host = self.host
        headers = {
            'Content-Type': 'application/json',
            'x-tts-access-token': self.access_token,
        }

        # Filter products that have a tiktok_item_id and split into batches of 20
        invalid_products = [p for p in products if not p.tiktok_item_id]
        if invalid_products:
            detail = 'Products missing TikTok item ID (skipped):\n' + '\n'.join(
                f'ID={p.id}, barcode={p.barcode}' for p in invalid_products
            )
            self._log(detail=detail, name='tiktok active product')
        product_ids = [product.tiktok_item_id for product in products if product.tiktok_item_id]
        batch_size = 20
        batches = [product_ids[i:i + batch_size] for i in range(0, len(product_ids), batch_size)]

        all_success = True
        for batch in batches:
            params = {
                "app_key": self.api_key,
                "shop_cipher": self.tiktok_shop_cipher,
                "timestamp": str(int(time.time())),
            }
            body = {"product_ids": batch}
            request_option = {
                "qs": params,
                "uri": uri,
                "headers": headers,
                "body": body,
            }
            sign = self.generate_sign(request_option=request_option, app_secret=self.api_secret)
            params["sign"] = sign

            url = host + uri
            payload = json.dumps(body)
            try:
                response = requests.request("POST", url, headers=headers, data=payload, params=params, timeout=(3, 30))
                data = json.loads(response.content)
                error = data.get('error')
                if response.status_code // 100 != 2:
                    self._log(response,
                              detail=f'Error api tiktok status code: {response.status_code} with error: {error}',
                              name='tiktok active product',
                              )
                    all_success = False
                    continue
                response_data = response.json()
                if response_data.get('code') != 0:
                    self._log(response,
                              detail=f'Error api TikTok response data: {response_data}, from product',
                              name='tiktok active product',
                              )
                    all_success = False
                    continue
                self._log(response,
                          detail=f'Successfully actived {len(batch)} product(s) on TikTok',
                          name='tiktok active product',
                          )
            except requests.exceptions.Timeout:
                self._log(detail=f'URL: {url}',
                          name='Cannot connect to tiktok sever!',
                          )
                all_success = False
            except Exception as e:
                self._log(python_exception=e,
                          name='Tiktok active product',
                          detail='Error traceback api tiktok')
                all_success = False

        return all_success

    def action_process_queue(self):
        self.env['tiktok.webhook.queue'].sudo()._cron_process_webhook_queue()

    @api.model
    def _cron_process_webhook_queue(self):
        self.env['tiktok.webhook.queue'].sudo()._cron_process_webhook_queue()

    # ================= Return Order =================
    def get_return_order(self, return_id):
        access_token = self.access_token
        headers = {
            "Content-Type": "application/json",
            "x-tts-access-token": f"{access_token}",
        }
        timestamp = int(time.time())
        if not self.tiktok_shop_cipher:
            self._log(
                python_traceback=traceback.format_exc(),
                name='Get order list failed',
                detail='Missing shop cipher',
            )
            return False
        params = {
            "app_key": self.api_key,
            "timestamp": timestamp,
            "shop_cipher": self.tiktok_shop_cipher,
        }
        body = {
            "return_ids": [str(return_id)]
        }
        uri = self.tiktok_search_return_order_path
        url = self.host + uri
        request_option = {
            "qs": params,
            "uri": uri,
            "headers": headers,
            "body": body,
        }

        sign = self.generate_sign(
            request_option=request_option,
            app_secret=self.api_secret,
        )
        params["sign"] = sign

        try:
            response = requests.post(url=url, params=params, headers=headers, json=body)
            if response.status_code // 100 != 2:
                self._log(
                    response=response,
                    detail=f'Error api tiktok status code: {response.status_code}',
                    name='Tiktok Get Return Order'
                )
                return False

            data = response.json().get('data')
            if not data or response.json().get("message").lower() != "success":
                self._log(
                    response=response,
                    detail=f'Error api tiktok with none data',
                    name='Tiktok Get Return Order'
                )
                return False
            self._log(
                response=response,
                detail=f'Successfully get return order from TikTok for return ID {return_id}',
                name='Tiktok Get Return Order'
            )
            return data
        except requests.exceptions.Timeout:
            self._log(
                detail=f'URL: {url}',
                name='Cannot connect to Tiktok sever!',
                )
            return False
        except Exception as e:
            self._log(python_exception=e,
                     name='Tiktok authorize shop',
                     detail='Error traceback api Tiktok')
            return False

    # ================= Get Tiktok Categories =================
    def sync_tiktok_categories(self):
        url = self.host + self.tiktok_get_category_path
        access_token = self.access_token
        headers = {
            "Content-Type": "application/json",
            "x-tts-access-token": f"{access_token}",
        }
        timestamp = int(time.time())
        params = {
            "app_key": self.api_key,
            "timestamp": timestamp,
            "shop_cipher": self.tiktok_shop_cipher,
            "locale": "vi-VN"
        }
        body = {}
        request_option = {
            "qs": params,
            "uri": self.tiktok_get_category_path,
            "headers": headers,
            "body": body,
        }
        sign = self.generate_sign(
            request_option=request_option,
            app_secret=self.api_secret,
        )
        params["sign"] = sign
        try:
            response = requests.get(url=url, params=params, headers=headers, json=body,  stream=False, timeout=(10, 120))
            if response.status_code // 100 != 2:
                self._log(
                    response=response,
                    detail=f'Error api tiktok status code: {response.status_code}',
                    name='Tiktok Get Categories'
                )
                return False

            response_json = json.loads(response.content.decode('utf-8'))
            data = response_json.get('data')
            if not data or response_json.get("message", "").lower() != "success":
                self._log(
                    response=response,
                    detail=f'Error api tiktok with none data',
                    name='Tiktok Get Categories'
                )
                return False
            self._log(
                response=response,
                detail=f'Successfully get tiktok Categories',
                name='Tiktok Get Categories'
            )
            return data
        except requests.exceptions.Timeout:
            self._log(
                detail=f'URL: {url}',
                name='Cannot connect to Tiktok sever!',
            )
            return False
        except Exception as e:
            self._log(python_exception=e,
                      name='Tiktok Get Categories',
                      detail='Error traceback api Tiktok')
            return False
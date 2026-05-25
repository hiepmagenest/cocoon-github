import datetime
import hashlib
import hmac
import json
import time
import traceback

import pytz
import requests
from odoo.exceptions import ValidationError
from odoo import fields, models, api


class ShoppeConfig(models.Model):
    _name = 'shopee.config'
    _description = 'Shoppe config'
    _inherit = ['marketplace.connector']

    channel = fields.Selection(default='shopee')
    # Shopee-specific fields
    shopee_shop_id = fields.Char(string='Shopee Shop ID')
    shopee_main_account_id = fields.Char(string='Shopee Main Account ID')
    # Paths
    shopee_url_get_token = fields.Char(string='Url get token')
    shopee_path_shop_auth_partner = fields.Char(string='Path shop auth partner')
    shopee_path_access_token_get = fields.Char(string='Path access token get')
    # Order
    shopee_path_get_order_list = fields.Char(string='Path get order list')
    shopee_path_get_order_detail = fields.Char(string='Path get order detail')
    shopee_get_order_time_from = fields.Char(string='Get order time from')
    shopee_get_order_time_to = fields.Char(string='Get order time to')
    shopee_update_order_time_from = fields.Char(string='Update order status time from')
    shopee_update_order_time_to = fields.Char(string='Update order status time to')
    # Product
    shopee_path_product_update_stock = fields.Char(string='Path product update stock')
    # Fulfillment
    shopee_path_get_shipping_parameter = fields.Char(string='Path get shipping parameter')
    shopee_path_ship_order = fields.Char(string='Path ship order')
    shopee_path_batch_ship_order = fields.Char(string='Path batch ship order')
    shopee_path_get_tracking_number = fields.Char(string='Get tracking number')
    shopee_path_get_shipping_document_parameter = fields.Char(string='Get shipping document parameter')
    shopee_path_create_shipping_document = fields.Char(string='Create shipping document')
    shopee_path_get_shipping_document_result = fields.Char(string='Get shipping document result')
    shopee_path_download_shipping_document = fields.Char(string='Download shipping document')
    shopee_path_get_discount = fields.Char(string='Path get discount')
    shopee_path_unlist_item = fields.Char(string='Path unlist item')
    shopee_update_price_path = fields.Char(string='Path update price')
    shopee_path_get_category = fields.Char(string='Path get category')
    # Return
    shopee_path_get_return_detail = fields.Char(string='Path get return detail')

    # ==========================================
    # Override base marketplace.connector methods
    # ==========================================

    def action_authorize(self):
        shopee_config = self.env.ref('advanced_shopee_integration.shopee_config_data').sudo()
        partner_id = int(shopee_config.api_key)
        tmp_partner_key = shopee_config.api_secret
        timest = int(time.time())
        host = shopee_config.host
        path = shopee_config.shopee_path_shop_auth_partner
        redirect_url = shopee_config.callback_url
        partner_key = tmp_partner_key.encode()
        tmp_base_string = "%s%s%s" % (partner_id, path, timest)
        base_string = tmp_base_string.encode()
        sign = hmac.new(partner_key, base_string, hashlib.sha256).hexdigest()
        url = host + path + "?partner_id=%s&timestamp=%s&sign=%s&redirect=%s" % (partner_id, timest, sign, redirect_url)
        return {
            'type': 'ir.actions.act_url',
            'url': url,
            'target': 'new',
        }

    def action_test_connection(self):
        super().action_test_connection()
        if self.channel != 'shopee':
            return None
        return self._cron_refresh_token_api_shopee()

    def action_refresh_token(self):
        super().action_refresh_token()
        if self.channel != 'shopee':
            return None
        return self._cron_refresh_token_api_shopee()

    def action_get_order_wizard(self):
        return {
            'name': '[DEV] Fetch Specific Shopee Order',
            'type': 'ir.actions.act_window',
            'view_mode': 'form',
            'target': 'new',
            'views': [(self.env.ref('advanced_shopee_integration.shopee_fetch_specific_order_view_form').id, 'form')],
            'res_model': 'shopee.fetch.specific.order.wizard'
        }

    def action_update_product_quantity(self):
        super().action_update_product_quantity()
        if self.channel != 'shopee':
            return None
        return self._cron_update_product_inventory_quantites_to_shopee(create_log=True)

    def action_sync_orders(self):
        super().action_sync_orders()
        if self.channel != 'shopee':
            return None
        return self.env['sale.order']._cron_sync_order_from_shopee()

    def action_update_order_status(self):
        super().action_update_order_status()
        if self.channel != 'shopee':
            return None
        return self.env['sale.order']._cron_update_order_status_from_shopee()

    def action_sync_categories(self):
        super().action_sync_categories()
        if self.channel != 'shopee':
            return None

        shopee_category = self.env['shopee.category'].sudo()
        data = self.sync_shopee_categories()
        result = shopee_category.sync_category_from_marketplace(data)
        if not result:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': "Failed",
                    'message': "Failed to sync categories from Shopee.",
                    'sticky': False,
                    'type': 'danger',
                }
            }
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': "Success",
                'message': "Categories synced successfully from Shopee.",
                'sticky': False,
                'type': 'success',
            }
        }

    # ==========================================
    # Shopee-specific internal methods
    # ==========================================

    def _create_marketplace_shipping_from_orders(self, order_list):
        """
        Create marketplace shipping records from Shopee orders if they don't exist.
        :param order_list: list of order dictionaries from Shopee API
        """
        if not order_list:
            return

        MarketplaceShipping = self.env['marketplace.shipping'].sudo()
        shipping_carriers = {}

        # Collect unique shipping carriers from orders and packages
        for order in order_list:
            # Get shipping carrier from package list
            package_list = order.get('package_list', [])
            for package in package_list:
                logistics_channel_id = package.get('logistics_channel_id')
                shipping_carrier = package.get('shipping_carrier')

                if logistics_channel_id and shipping_carrier:
                    if str(logistics_channel_id) not in shipping_carriers:
                        shipping_carriers[str(logistics_channel_id)] = shipping_carrier

        if not shipping_carriers:
            return

        # Check existing shipping carriers
        existing_carriers = MarketplaceShipping.search([
            ('shopee_logistics_channel_id', 'in', list(shipping_carriers.keys()))
        ])
        existing_carrier_ids = set(existing_carriers.mapped('shopee_logistics_channel_id'))

        # Create new shipping carriers
        new_carriers = []
        for channel_id, carrier_name in shipping_carriers.items():
            if channel_id not in existing_carrier_ids:
                new_carriers.append({
                    'name': carrier_name,
                    'shopee_logistics_channel_id': channel_id,
                })

        if new_carriers:
            created = MarketplaceShipping.create(new_carriers)
            self.env['marketplace.api.log'].log_outgoing_request(
                detail=f"Created {len(created)} new marketplace shipping carriers:\n" +
                       "\n".join([f"- {c['name']} (ID: {c['shopee_logistics_channel_id']})" for c in new_carriers]),
                name='Create Marketplace Shipping Carriers',
                channel='shopee'
            )

    def _cron_refresh_token_api_shopee(self):
        shopee_config = self.env.ref('advanced_shopee_integration.shopee_config_data')
        shop_id = int(shopee_config.shopee_shop_id)
        partner_id = int(shopee_config.api_key)
        tmp_partner_key = shopee_config.api_secret
        timest = int(time.time())
        host = shopee_config.host
        path = shopee_config.shopee_path_access_token_get
        param = {
            "shop_id": shop_id,
            "refresh_token": shopee_config.refresh_token,
            "partner_id": partner_id
        }
        tmp_base_string = "%s%s%s" % (partner_id, path, timest)
        base_string = tmp_base_string.encode()
        partner_key = tmp_partner_key.encode()
        sign = hmac.new(partner_key, base_string, hashlib.sha256).hexdigest()
        url = host + path + "?partner_id=%s&timestamp=%s&sign=%s" % (partner_id, timest, sign)
        headers = {"Content-Type": "application/json"}
        try:
            response = requests.post(url, json=param, headers=headers, timeout=(3, 30))
            data = json.loads(response.content)
            error = data.get('error')
            if response.status_code // 100 != 2:
                return self.env['marketplace.api.log'].log_outgoing_request(response,
                                                         detail=f'Error api shopee status code: {response.status_code} with error: {error}',
                                                         name='Shopee refresh access token', channel='shopee')
            if error:
                return self.env['marketplace.api.log'].log_outgoing_request(response,
                                                         detail=f'Error api shopee: {error}',
                                                         name='Shopee refresh access token', channel='shopee')
            expires_at = datetime.datetime.now() + datetime.timedelta(seconds=data.get('expire_in'))
            shopee_config.write({
                'access_token': data.get("access_token"),
                'refresh_token': data.get("refresh_token"),
                'expires_at': expires_at,
            })
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': "Success",
                    'message': "Connect successfully from Shopee.",
                    'sticky': False,
                    'type': 'success',
                },
            }
        except requests.exceptions.Timeout:
            self.env['marketplace.api.log'].sudo().log_outgoing_request(detail=f'URL: {url}',
                                                                   name='Cannot connect to shopee sever!',
                                                                   channel='shopee')
        except Exception as e:
            self.env['marketplace.api.log'].sudo().log_outgoing_request(python_exception=e,
                                                            python_traceback=traceback.format_exc(),
                                                            name='Shopee refresh access token', channel='shopee',
                                                            detail='Error traceback api Shopee')
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': "Failed",
                    'message': "Connect Shopee failed!!!",
                    'sticky': False,
                    'type': 'danger',
                },
            }

    def button_update_product_inventory_quantites_to_shopee(self):
        self._cron_update_product_inventory_quantites_to_shopee(create_log=True)

    def _cron_update_product_inventory_quantites_to_shopee(self, **kwargs):
        create_log = kwargs.get('create_log', False)
        CRON_TIME_LIMIT = 40
        start_time = time.perf_counter()
        shopee_config = self.env.ref('advanced_shopee_integration.shopee_config_data').sudo()
        access_token = shopee_config.access_token
        shop_id = int(shopee_config.shopee_shop_id)
        partner_id = int(shopee_config.api_key)
        tmp_partner_key = shopee_config.api_secret
        timest = int(time.time())
        host = shopee_config.host
        percentage_of_available_inventory = shopee_config.percentage_of_available_inventory
        path = shopee_config.shopee_path_product_update_stock
        lst_product = self.env['marketplace.product.mapping'].sudo().search(
            [('need_sync_to_shoppe', '=', True), ('shopee_item_id', '!=', False),
             ('shopee_item_model_id', '!=', False), ('shopee_error_count', '<', 3)])
        lst_error = []
        lst_product_updated = []
        for product in lst_product:
            if time.perf_counter() - start_time >= CRON_TIME_LIMIT:
                if lst_error and create_log:
                    detail = f'List {len(lst_error)} products error:\n' + '\n'.join(lst_error)
                    self.env['marketplace.api.log'].log_outgoing_request(detail=detail,
                                                             name='Shopee update product inventory quantites',
                                                             channel='shopee')
                if lst_product_updated:
                    detail = f'List {len(lst_product_updated)} products inventory quantites updated!\n' + '\n'.join(str(item) for item in lst_product_updated)
                    self.env['marketplace.api.log'].log_outgoing_request(detail=detail,
                                                             name='Successfully updated product shopee inventory quantites',
                                                             channel='shopee')
                self.env.cr.commit()
                return
            shopee_warehouse = self.env.ref('advanced_marketplace_integration.warehouse_shopee').sudo()
            stock_quant = self.env['stock.quant'].sudo().search([
                ('product_id.shopee_item_id', '=', product.shopee_item_id),
                ('product_id.shopee_item_model_id', '=', product.shopee_item_model_id),
                ("location_id.usage", "=", "internal"),
                ('location_id.warehouse_id', '=', shopee_warehouse.id),
                ("on_hand", "=", True)
            ])
            total_available_qty = int(sum(quant.available_quantity for quant in stock_quant))
            payload = {
                "item_id": int(product.shopee_item_id),
                "stock_list": [
                    {
                        "model_id": int(product.shopee_item_model_id) if product.shopee_item_model_id else 0,
                        "seller_stock": [
                            {
                                "stock": total_available_qty
                            }
                        ]
                    }
                ]
            }
            tmp_base_string = "%s%s%s%s%s" % (partner_id, path, timest, access_token, shop_id)
            base_string = tmp_base_string.encode()
            partner_key = tmp_partner_key.encode()
            sign = hmac.new(partner_key, base_string, hashlib.sha256).hexdigest()
            url = host + path
            params = {
                "shop_id": shop_id,
                "access_token": access_token,
                "partner_id": partner_id,
                "sign": sign,
                "timestamp": timest
            }
            headers = {"Content-Type": "application/json"}
            payload_data = json.dumps(payload)
            try:
                response = requests.request("POST", url, headers=headers, data=payload_data, params=params, timeout=(3, 30))
                data = json.loads(response.content)
                self.env.cr.execute("""
                                    UPDATE marketplace_product_mapping
                                    SET last_synced_to_shopee = %s
                                    WHERE id = %s
                                    """, (datetime.datetime.now(), product.id))
                self.env.cr.commit()
                error = data.get('error')
                if response.status_code // 100 != 2:
                    product.shopee_error_count += 1
                    self.env['marketplace.api.log'].log_outgoing_request(response, record=product,
                                                             detail=f'Error api shopee status code: {response.status_code} with error: {error}',
                                                             name='Shopee update product inventory quantites', channel='shopee')
                    continue
                if error:
                    product.shopee_error_count += 1
                    detail = data.get('message', '')
                    error = f'Shopee API Error: {detail or error} - Product with Shopee Item ID: {product.shopee_item_id} and Shopee Item Model ID: {product.shopee_item_model_id}'
                    lst_error.append(error)
                    continue
                if product.shopee_error_count > 0:
                    product.shopee_error_count = 0
                lst_product_updated.append(product.barcode)
                self.env.cr.execute("""
                                    UPDATE marketplace_product_mapping
                                    SET need_sync_to_shoppe = %s
                                    WHERE id = %s
                                    """, (False, product.id))
                self.env.cr.commit()
            except requests.exceptions.Timeout:
                product.shopee_error_count += 1
                return self.env['marketplace.api.log'].sudo().log_outgoing_request(detail=f'URL: {url}', record=product,
                                                                       name='Cannot connect to shopee sever!',
                                                                       channel='shopee')
            except Exception as e:
                product.shopee_error_count += 1
                self.env['marketplace.api.log'].sudo().log_outgoing_request(response, python_exception=e,
                                                                python_traceback=traceback.format_exc(), record=product,
                                                                name='Shopee update product inventory quantites', channel='shopee',
                                                                detail='Error traceback api Shopee')
                break

        if lst_error and create_log:
            detail = f'List {len(lst_error)} products error:\n' + '\n'.join(lst_error)
            self.env['marketplace.api.log'].log_outgoing_request(detail=detail,
                                                     name='Shopee update product inventory quantites',
                                                     channel='shopee')
        if lst_product_updated:
            detail = f'List {len(lst_product_updated)} products inventory quantites updated!\n' + '\n'.join(str(item) for item in lst_product_updated)
            self.env['marketplace.api.log'].log_outgoing_request(detail=detail,
                                                     name='Successfully updated product shopee inventory quantites',
                                                     channel='shopee')


    def button_update_product_inventory_quantites_to_shopee(self):
        self._cron_update_product_inventory_quantites_to_shopee(create_log=True)

    # Deactivate product
    def deactivate_active_shopee_products(self, products, active=False):
        """Unlist (deactivate) one or more products on Shopee.

        :param products: list of products to deactivate
        :return: dict with 'success_list' and 'failure_list' from Shopee, or None on error
        """
        access_token = self.access_token
        shop_id = int(self.shopee_shop_id)
        partner_id = int(self.api_key)
        tmp_partner_key = self.api_secret
        timest = int(time.time())
        host = self.host
        path = self.shopee_path_unlist_item

        tmp_base_string = "%s%s%s%s%s" % (partner_id, path, timest, access_token, shop_id)
        sign = hmac.new(tmp_partner_key.encode(), tmp_base_string.encode(), hashlib.sha256).hexdigest()

        url = host + path
        params = {
            "shop_id": shop_id,
            "access_token": access_token,
            "partner_id": partner_id,
            "sign": sign,
            "timestamp": timest,
        }
        valid_products = [p for p in products if p.shopee_item_id]
        invalid_products = [p for p in products if not p.shopee_item_id]
        if invalid_products:
            detail = 'Products missing Shopee item ID (skipped):\n' + '\n'.join(
                f'ID={p.id}, barcode={p.barcode}' for p in invalid_products
            )
            self._log(detail=detail, name='Shopee deactivate product')
        if not valid_products:
            return False
        payload = {
            "item_list": [{"item_id": int(p.shopee_item_id), "unlist": active} for p in valid_products]
        }
        headers = {"Content-Type": "application/json"}
        try:
            response = requests.post(url, json=payload, headers=headers, params=params, timeout=(3, 30))
            data = json.loads(response.content)
            error = data.get('error')
            if response.status_code // 100 != 2:
                self._log(
                    response=response,
                    detail=f'Error api shopee status code: {response.status_code} with error: {error}',
                    name='Shopee deactivate product'
                )
                return False
            if error:
                self._log(
                    response,
                    detail=f'Error api shopee: {error} - {data.get("message", "")}',
                    name='Shopee deactivate product'
                )
                return False
            result = data.get('response', {})
            failure_list = result.get('failure_list', [])
            success_list = result.get('success_list', [])
            if failure_list:
                detail = 'Failed to deactivate items:\n' + '\n'.join(
                    f'item_id={f["item_id"]}: {f.get("failed_reason", "")}' for f in failure_list
                )
                self._log(
                    detail=detail,
                    name='Shopee deactivate product'
                )
            if success_list:
                detail = 'Successfully deactivated items:\n' + '\n'.join(
                    f'item_id={s["item_id"]}' for s in success_list
                )
                self._log(
                    detail=detail,
                    name='Shopee deactivate product'
                )
            return True
        except requests.exceptions.Timeout:
            self._log(
                detail=f'URL: {url}',
                name='Cannot connect to shopee server!'
            )
            return False
        except Exception as e:
            self._log(
                python_exception=e,
                name='Shopee deactivate product',
                detail='Error traceback api Shopee'
            )
            return False

    # ================= Get Shopee Categories =================
    def sync_shopee_categories(self):
        shopee_config = self.env.ref('advanced_shopee_integration.shopee_config_data').sudo()
        access_token = shopee_config.access_token
        shop_id = int(shopee_config.shopee_shop_id)
        partner_id = int(shopee_config.api_key)
        tmp_partner_key = shopee_config.api_secret
        timest = int(time.time())
        host = shopee_config.host
        path = shopee_config.shopee_path_get_category

        tmp_base_string = "%s%s%s%s%s" % (partner_id, path, timest, access_token, shop_id)
        sign = hmac.new(tmp_partner_key.encode(), tmp_base_string.encode(), hashlib.sha256).hexdigest()

        url = host + path
        params = {
            "shop_id": shop_id,
            "access_token": access_token,
            "partner_id": partner_id,
            "sign": sign,
            "timestamp": timest,
            "language": "en / vi",
        }
        headers = {"Content-Type": "application/json"}
        try:
            response = requests.get(url, params=params, headers=headers, timeout=(3, 30))
            if response.status_code // 100 != 2:
                self._log(
                    response=response,
                    detail=f'Error api shopee status code: {response.status_code}',
                    name='Shopee Get Categories'
                )
                return False

            data = json.loads(response.content)
            error = data.get('error')
            if error:
                self._log(
                    response=response,
                    detail=f'Error api shopee: {error} - {data.get("message", "")}',
                    name='Shopee Get Categories'
                )
                return False

            result = data.get('response')
            if not result:
                self._log(
                    response=response,
                    detail='Error api shopee: empty response',
                    name='Shopee Get Categories'
                )
                return False

            self._log(
                response=response,
                detail='Successfully get Shopee Categories',
                name='Shopee Get Categories'
            )
            return result
        except requests.exceptions.Timeout:
            self._log(
                detail=f'URL: {url}',
                name='Cannot connect to Shopee server!'
            )
            return False
        except Exception as e:
            self._log(
                python_exception=e,
                name='Shopee Get Categories',
                detail='Error traceback api Shopee'
            )
            return False

    # ================= Get Return Order =================
    def get_return_order(self, return_sn):
        """Fetch Shopee return detail by return_sn and normalise to the shared
        ``{'return_orders': [{'order_id': <order_sn>, ...}]}`` format expected
        by ``cocoon.return.scanner._find_sale_order_from_return_package``.

        API: GET /api/v2/returns/get_return_detail
        Docs param: ``return_sn`` — the return serial number scanned from the package.
        """
        access_token = self.access_token
        shop_id = int(self.shopee_shop_id)
        partner_id = int(self.api_key)
        partner_key = self.api_secret
        timest = int(time.time())
        path = self.shopee_path_get_return_detail

        if not path:
            self._log(
                detail='shopee_path_get_return_detail is not configured.',
                name='Shopee Get Return Detail',
            )
            return False

        # Shopee V2 HMAC-SHA256: partner_id + path + timestamp + access_token + shop_id
        base_string = "%s%s%s%s%s" % (partner_id, path, timest, access_token, shop_id)
        sign = hmac.new(partner_key.encode(), base_string.encode(), hashlib.sha256).hexdigest()

        url = self.host + path
        params = {
            "partner_id": partner_id,
            "shop_id": shop_id,
            "access_token": access_token,
            "timestamp": timest,
            "sign": sign,
            "return_sn": return_sn,
        }
        headers = {"Content-Type": "application/json"}
        try:
            response = requests.get(url, params=params, headers=headers, timeout=(3, 30))
            if response.status_code // 100 != 2:
                self._log(
                    response=response,
                    detail=f'Error api Shopee status code: {response.status_code}',
                    name='Shopee Get Return Detail',
                )
                return False

            data = json.loads(response.content)
            error = data.get('error')
            if error:
                self._log(
                    response=response,
                    detail=f'Error api Shopee: {error} - {data.get("message", "")}',
                    name='Shopee Get Return Detail',
                )
                return False

            result = data.get('response')
            if not result:
                self._log(
                    response=response,
                    detail='Error api Shopee: empty response body',
                    name='Shopee Get Return Detail',
                )
                return False

            order_sn = result.get('order_sn')
            if not order_sn:
                self._log(
                    response=response,
                    detail=f'Return detail for {return_sn} has no order_sn',
                    name='Shopee Get Return Detail',
                )
                return False

            self._log(
                response=response,
                detail=f'Successfully fetched return detail for return_sn {return_sn}',
                name='Shopee Get Return Detail',
            )
            # Normalise to the shared format used by cocoon.return.scanner
            return {
                'return_orders': [{
                    'order_id': order_sn,
                    'return_sn': result.get('return_sn', return_sn),
                    'status': result.get('status'),
                    'refund_amount': result.get('refund_amount'),
                }]
            }
        except requests.exceptions.Timeout:
            self._log(
                detail=f'URL: {url}',
                name='Cannot connect to Shopee server!',
            )
            return False
        except Exception as e:
            self._log(
                python_exception=e,
                name='Shopee Get Return Detail',
                detail='Error traceback api Shopee',
            )
            return False

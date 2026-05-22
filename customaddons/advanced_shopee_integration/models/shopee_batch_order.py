# -*- coding: utf-8 -*-
import hashlib
import hmac
import json
import time
import traceback

import requests
from odoo import models


class ShopeeConfigBatchOrder(models.Model):
    _inherit = 'shopee.config'

    # ------------------------------------------------------------------
    # Override batch-order hooks
    # ------------------------------------------------------------------

    def confirm_order_shipping(self, order):
        """Ship the Shopee order (change status to READY_TO_SHIP → shipped)."""
        if self.channel != 'shopee':
            return False
        if not order.shopee_id:
            self._log(name='Shopee confirm order', detail=f'Order {order.name}: thiếu shopee_id')
            return False

        shop_id = int(self.shopee_shop_id)
        partner_id = int(self.api_key)
        partner_key = self.api_secret.encode()
        access_token = self.access_token
        timest = int(time.time())
        path = self.shopee_path_ship_order
        host = self.host

        sign_str = f'{partner_id}{path}{timest}{access_token}{shop_id}'
        sign = hmac.new(partner_key, sign_str.encode(), hashlib.sha256).hexdigest()

        url = host + path
        params = {
            'shop_id': shop_id,
            'access_token': access_token,
            'partner_id': partner_id,
            'sign': sign,
            'timestamp': timest,
        }
        body = {'order_sn': order.shopee_id, 'dropoff': {}}
        if order.shopee_package_number:
            body['package_number'] = order.shopee_package_number

        try:
            response = requests.post(url, json=body, params=params, timeout=(3, 30))
            data = response.json()
            if response.status_code // 100 != 2 or data.get('error'):
                self._log(
                    response=response,
                    name='Shopee confirm order',
                    detail=f'Order {order.name}: {data.get("message", data.get("error", ""))}',
                )
                return False
            return True
        except requests.exceptions.Timeout:
            self._log(name='Shopee confirm order', detail=f'Timeout - order {order.name}')
            return False
        except Exception as e:
            self._log(
                python_exception=e,
                python_traceback=traceback.format_exc(),
                name='Shopee confirm order',
                detail=f'Order {order.name}',
            )
            return False

    def fetch_shipping_label(self, order):
        """Download the Shopee shipping label PDF for the given order.

        Shopee label flow:
          1. create_shipping_document → starts async doc generation
          2. get_shipping_document_result → poll until ready
          3. download_shipping_document   → returns binary PDF
        """
        if self.channel != 'shopee':
            return False
        if not order.shopee_id:
            self._log(name='Shopee fetch label', detail=f'Order {order.name}: thiếu shopee_id')
            return False

        shop_id = int(self.shopee_shop_id)
        partner_id = int(self.api_key)
        partner_key = self.api_secret.encode()
        access_token = self.access_token
        host = self.host

        def _sign(path):
            timest = int(time.time())
            sign_str = f'{partner_id}{path}{timest}{access_token}{shop_id}'
            sign = hmac.new(partner_key, sign_str.encode(), hashlib.sha256).hexdigest()
            return timest, sign

        order_entry = {'order_sn': order.shopee_id}
        if order.shopee_package_number:
            order_entry['package_number'] = order.shopee_package_number

        # Step 1: create shipping document
        path_create = self.shopee_path_create_shipping_document
        timest, sign = _sign(path_create)
        try:
            response = requests.post(
                host + path_create,
                json={'order_list': [order_entry]},
                params={
                    'shop_id': shop_id, 'access_token': access_token,
                    'partner_id': partner_id, 'sign': sign, 'timestamp': timest,
                },
                timeout=(3, 30),
            )
            data = response.json()
            if response.status_code // 100 != 2 or data.get('error'):
                self._log(response=response, name='Shopee create shipping document',
                          detail=f'Order {order.name}: {data.get("message", "")}')
                return False
        except Exception as e:
            self._log(python_exception=e, python_traceback=traceback.format_exc(),
                      name='Shopee create shipping document', detail=f'Order {order.name}')
            return False

        # Step 2: poll for result (up to 10 attempts × 3 s)
        path_result = self.shopee_path_get_shipping_document_result
        for _ in range(10):
            time.sleep(3)
            timest, sign = _sign(path_result)
            try:
                resp = requests.post(
                    host + path_result,
                    json={'order_list': [order_entry]},
                    params={
                        'shop_id': shop_id, 'access_token': access_token,
                        'partner_id': partner_id, 'sign': sign, 'timestamp': timest,
                    },
                    timeout=(3, 30),
                )
                result_data = resp.json()
                status_list = (result_data.get('response') or {}).get('result_list', [])
                if status_list and status_list[0].get('status') == 'READY':
                    break
            except Exception:
                pass
        else:
            self._log(name='Shopee fetch label',
                      detail=f'Order {order.name}: label không sẵn sàng sau 30 giây.')
            return False

        # Step 3: download
        path_dl = self.shopee_path_download_shipping_document
        timest, sign = _sign(path_dl)
        try:
            resp = requests.post(
                host + path_dl,
                json={'order_list': [order_entry]},
                params={
                    'shop_id': shop_id, 'access_token': access_token,
                    'partner_id': partner_id, 'sign': sign, 'timestamp': timest,
                },
                timeout=(5, 60),
            )
            if resp.status_code // 100 != 2:
                self._log(response=resp, name='Shopee download label', detail=f'Order {order.name}')
                return False
            content_type = resp.headers.get('Content-Type', '')
            if 'pdf' in content_type or 'octet-stream' in content_type:
                return resp.content
            # Some responses wrap the PDF as base64 JSON
            try:
                payload = resp.json()
                b64 = (payload.get('response') or {}).get('result')
                if b64:
                    import base64
                    return base64.b64decode(b64)
            except Exception:
                pass
            return resp.content if resp.content else False
        except Exception as e:
            self._log(python_exception=e, python_traceback=traceback.format_exc(),
                      name='Shopee download label', detail=f'Order {order.name}')
            return False

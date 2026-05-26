# -*- coding: utf-8 -*-
import json
import time
import traceback

import requests
from odoo import models

_CHUNK = 50  # TikTok batch API limit


class TiktokConfigBatchOrder(models.Model):
    _inherit = 'tiktok.config'

    # ------------------------------------------------------------------
    # Override batch-order hooks
    # ------------------------------------------------------------------

    def confirm_order_shipping(self, order):
        """Ship the TikTok package (AWAITING_SHIPMENT → AWAITING_COLLECTION)."""
        if self.channel != 'tiktok':
            return False
        if not order.tiktok_package_id:
            self._log(name='TikTok confirm order', detail=f'Order {order.name}: thiếu tiktok_package_id')
            return False

        uri = self.tiktok_ship_package_path.format(package_id=order.tiktok_package_id)

        timestamp = int(time.time())
        headers = {
            'Content-Type': 'application/json',
            'x-tts-access-token': self.access_token,
        }
        params = {
            'app_key': self.api_key,
            'timestamp': str(timestamp),
            'shop_cipher': self.tiktok_shop_cipher,
            'shop_id': self.tiktok_shop_id,
        }
        body = {
            'handover_method': 'PICKUP'
        }
        request_option = {'qs': params, 'uri': uri, 'headers': headers, 'body': body}
        sign = self.generate_sign(request_option=request_option, app_secret=self.api_secret)
        params['sign'] = sign
        url = self.host + uri

        try:
            response = requests.post(url, params=params, headers=headers, json=body, timeout=(3, 30))
            data = response.json()
            if response.status_code // 100 != 2 or data.get('code') != 0:
                self._log(
                    response=response,
                    name='TikTok confirm order',
                    detail=f'Order {order.name}: {data.get("message", "")}',
                )
                return False
            return True
        except requests.exceptions.Timeout:
            self._log(name='TikTok confirm order', detail=f'Timeout - order {order.name}')
            return False
        except Exception as e:
            self._log(
                python_exception=e,
                python_traceback=traceback.format_exc(),
                name='TikTok confirm order',
                detail=f'Order {order.name}',
            )
            return False

    def batch_confirm_orders(self, orders, log_lines):
        """Ship TikTok packages in batch using the Batch Ship Packages API."""
        if self.channel != 'tiktok':
            for order in orders:
                log_lines.append(f'[SKIP] {order.name}: connector không phải TikTok.')
            return {o: False for o in orders}

        if not self.tiktok_batch_ship_package_path:
            for order in orders:
                log_lines.append(f'[SKIP] {order.name}: tiktok_batch_ship_package_path chưa cấu hình.')
            return {o: False for o in orders}

        results = {}
        valid_orders = []
        for order in orders:
            if not order.tiktok_package_id:
                log_lines.append(f'[SKIP] {order.name}: thiếu tiktok_package_id.')
                results[order] = False
            else:
                valid_orders.append(order)

        if not valid_orders:
            return results

        uri = self.tiktok_batch_ship_package_path
        url = self.host + uri

        for i in range(0, len(valid_orders), _CHUNK):
            chunk = valid_orders[i:i + _CHUNK]
            timestamp = int(time.time())
            headers = {
                'Content-Type': 'application/json',
                'x-tts-access-token': self.access_token,
            }
            params = {
                'app_key': self.api_key,
                'timestamp': str(timestamp),
                'shop_cipher': self.tiktok_shop_cipher,
                'shop_id': self.tiktok_shop_id,
            }
            body = {
                'packages': [
                    {'id': order.tiktok_package_id, 'handover_method': 'PICKUP'}
                    for order in chunk
                ]
            }
            request_option = {'qs': params, 'uri': uri, 'headers': headers, 'body': body}
            params['sign'] = self.generate_sign(request_option=request_option, app_secret=self.api_secret)

            try:
                response = requests.post(url, params=params, headers=headers, json=body, timeout=(3, 30))
                data = response.json()
                if response.status_code // 100 != 2 or data.get('code') != 0:
                    msg = data.get('message', '')
                    self._log(response=response, name='TikTok batch confirm orders',
                              detail=f'chunk {i // _CHUNK + 1}: {msg}')
                    for order in chunk:
                        log_lines.append(f'[FAIL] {order.name}: batch_ship_package - {msg}')
                        results[order] = False
                    continue

                fail_map = {
                    f['package_id']: f
                    for f in ((data.get('data') or {}).get('fail_list') or [])
                }
                for order in chunk:
                    if order.tiktok_package_id in fail_map:
                        errors = fail_map[order.tiktok_package_id].get('errors') or []
                        err_msg = errors[0].get('message', '') if errors else ''
                        log_lines.append(f'[FAIL] {order.name}: batch_ship_package - {err_msg}')
                        results[order] = False
                    else:
                        log_lines.append(f'[OK] {order.name}: xác nhận vận chuyển thành công.')
                        results[order] = True

            except requests.exceptions.Timeout:
                self._log(name='TikTok batch confirm orders',
                          detail=f'Timeout - chunk {i // _CHUNK + 1}')
                for order in chunk:
                    log_lines.append(f'[FAIL] {order.name}: batch_ship_package - Timeout.')
                    results[order] = False
            except Exception as e:
                self._log(python_exception=e, python_traceback=traceback.format_exc(),
                          name='TikTok batch confirm orders',
                          detail=f'chunk {i // _CHUNK + 1}, {len(chunk)} orders')
                for order in chunk:
                    log_lines.append(f'[FAIL] {order.name}: batch_ship_package - {e}')
                    results[order] = False

        return results

    def fetch_shipping_label(self, order):
        """Download the TikTok shipping label PDF for the given order."""
        if self.channel != 'tiktok':
            return False
        if not order.tiktok_package_id:
            self._log(name='TikTok fetch label', detail=f'Order {order.name}: thiếu tiktok_package_id')
            return False

        uri = self.tiktok_shipping_document_path.format(package_id=order.tiktok_package_id)
        timestamp = int(time.time())
        headers = {
            'Content-Type': 'application/json',
            'x-tts-access-token': self.access_token,
        }
        params = {
            'app_key': self.api_key,
            'timestamp': str(timestamp),
            'shop_cipher': self.tiktok_shop_cipher,
            'shop_id': self.tiktok_shop_id,
            'document_type': 'SHIPPING_LABEL',
        }
        body = {}
        request_option = {'qs': params, 'uri': uri, 'headers': headers, 'body': body}
        sign = self.generate_sign(request_option=request_option, app_secret=self.api_secret)
        params['sign'] = sign
        url = self.host + uri

        try:
            response = requests.get(url, params=params, headers=headers, json=body, timeout=(5, 60))
            if response.status_code // 100 != 2:
                self._log(response=response, name='TikTok fetch label', detail=f'Order {order.name}')
                return False
            content_type = response.headers.get('Content-Type', '')
            if 'pdf' in content_type or 'octet-stream' in content_type:
                return response.content
            # Response may contain a URL to the PDF
            data = response.json()
            if data.get('code') != 0:
                self._log(response=response, name='TikTok fetch label',
                          detail=f'Order {order.name}: code={data.get("code")} msg={data.get("message")}')
                return False
            doc_url = data.get('data', {}).get('doc_url')
            if not doc_url:
                self._log(name='TikTok fetch label', detail=f'Order {order.name}: no document_url')
                return False
            pdf_response = requests.get(doc_url, timeout=(5, 30))
            if pdf_response.status_code // 100 != 2:
                self._log(name='TikTok fetch label', detail=f'Order {order.name}: failed to download from URL')
                return False
            return pdf_response.content
        except requests.exceptions.Timeout:
            self._log(name='TikTok fetch label', detail=f'Timeout - order {order.name}')
            return False
        except Exception as e:
            self._log(
                python_exception=e,
                python_traceback=traceback.format_exc(),
                name='TikTok fetch label',
                detail=f'Order {order.name}',
            )
            return False

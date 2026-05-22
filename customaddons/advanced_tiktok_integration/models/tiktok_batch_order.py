# -*- coding: utf-8 -*-
import json
import time
import traceback

import requests
from odoo import models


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

        uri = self.tiktok_ship_package_path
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
            'package_id': order.tiktok_package_id,
            'handover_method': 'PICK_UP',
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

    def fetch_shipping_label(self, order):
        """Download the TikTok shipping label PDF for the given order."""
        if self.channel != 'tiktok':
            return False
        if not order.tiktok_package_id:
            self._log(name='TikTok fetch label', detail=f'Order {order.name}: thiếu tiktok_package_id')
            return False

        uri = self.tiktok_shipping_document_path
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
            'package_ids': [order.tiktok_package_id],
            'document_type': 'SHIPPING_LABEL',
        }
        request_option = {'qs': params, 'uri': uri, 'headers': headers, 'body': body}
        sign = self.generate_sign(request_option=request_option, app_secret=self.api_secret)
        params['sign'] = sign
        url = self.host + uri

        try:
            response = requests.post(url, params=params, headers=headers, json=body, timeout=(5, 60))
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
            packages = (data.get('data') or {}).get('packages', [])
            if not packages:
                self._log(name='TikTok fetch label', detail=f'Order {order.name}: no packages in response')
                return False
            doc_url = packages[0].get('document_url') or packages[0].get('url')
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

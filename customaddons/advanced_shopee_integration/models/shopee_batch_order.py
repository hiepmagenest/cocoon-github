# -*- coding: utf-8 -*-
import base64
import hashlib
import hmac
import io
import time
import traceback

import requests
from odoo import models

_CHUNK = 50  # Shopee batch API limit


class ShopeeConfigBatchOrder(models.Model):
    _inherit = 'shopee.config'

    # ------------------------------------------------------------------
    # Batch processing (Shopee-specific optimisation)
    # ------------------------------------------------------------------

    def batch_confirm_orders(self, orders, log_lines):
        """Confirm shipping for Shopee orders using batch_ship_order.

        Step 1: get_shipping_parameter once → shared pickup address.
        Step 2: batch_ship_order in chunks of 50.

        Logs per-order results into log_lines.
        Returns {order: True/False}.
        """
        if not orders:
            return {}

        # Step 1: get_shipping_parameter once (address is shop-level)
        try:
            first = next(o for o in orders if o.shopee_id)
            param = self._shopee_request(
                'GET', self.shopee_path_get_shipping_parameter,
                params={'order_sn': first.shopee_id},
            )
            address_list = ((param.get('pickup') or {}).get('address_list') or [])
        except Exception as e:
            msg = f'get_shipping_parameter thất bại: {e}'
            for order in orders:
                log_lines.append(f'[FAIL] {order.name}: {msg}')
            return {o: False for o in orders}

        pickup_payload = {}
        if address_list:
            pickup_payload['address_id'] = address_list[0]['address_id']
            slots = address_list[0].get('time_slot_list') or []
            if slots:
                pickup_payload['pickup_time_id'] = slots[0]['pickup_time_id']

        results = {}
        order_list = list(orders)

        for i in range(0, len(order_list), _CHUNK):
            chunk = order_list[i:i + _CHUNK]
            entries = []
            for order in chunk:
                if not order.shopee_id:
                    log_lines.append(f'[SKIP] {order.name}: thiếu shopee_id')
                    results[order] = False
                    continue
                entry = {'order_sn': order.shopee_id}
                if pickup_payload:
                    entry['pickup'] = pickup_payload
                entries.append((order, entry))

            if not entries:
                continue

            try:
                resp = self._shopee_request(
                    'POST', self.shopee_path_batch_ship_order,
                    json={'order_list': [ent for _, ent in entries]},
                )
                result_map = {r['order_sn']: r for r in (resp.get('result_list') or [])}
                for order, ent in entries:
                    r = result_map.get(ent['order_sn'], {})
                    fail = r.get('fail_error') or r.get('fail_message') or ''
                    if fail:
                        log_lines.append(f'[FAIL] {order.name}: batch_ship_order - {fail}')
                        results[order] = False
                    else:
                        log_lines.append(f'[OK] {order.name}: xác nhận vận chuyển thành công.')
                        results[order] = True
            except Exception as e:
                for order, _ in entries:
                    log_lines.append(f'[FAIL] {order.name}: batch_ship_order - {e}')
                    results[order] = False

        return results

    def batch_fetch_shipping_labels(self, orders, log_lines):
        """Fetch and merge shipping label PDFs for a set of Shopee orders.

        Per order  : get_tracking_number (no batch API).
        Per chunk  : create_shipping_document
                     → poll get_shipping_document_result (filter READY progressively)
                     → download_shipping_document.

        Returns (combined_pdf_bytes | None, {order: error_message}).
        """
        try:
            from pypdf import PdfReader, PdfWriter
        except ImportError:
            from PyPDF2 import PdfReader, PdfWriter

        errors = {}
        writer = PdfWriter()
        order_list = list(orders)

        for i in range(0, len(order_list), _CHUNK):
            chunk = order_list[i:i + _CHUNK]

            # --- Step 1: get_tracking_number per order (no batch API) ---
            order_entries = {}  # order → {order_sn, tracking_number}
            for order in chunk:
                if not order.shopee_id:
                    errors[order] = 'thiếu shopee_id'
                    log_lines.append(f'[FAIL] {order.name}: thiếu shopee_id')
                    continue
                try:
                    tn_resp = self._shopee_request(
                        'GET', self.shopee_path_get_tracking_number,
                        params={'order_sn': order.shopee_id},
                    )
                    tracking_number = tn_resp.get('tracking_number')
                    if not tracking_number:
                        raise ValueError('tracking_number chưa có, thử lại sau.')
                    order_entries[order] = {
                        'order_sn': order.shopee_id,
                        'tracking_number': tracking_number,
                    }
                    order.sudo().write({'tracking_number': tracking_number})
                    log_lines.append(f'[OK] {order.name}: tracking={tracking_number}')
                except Exception as e:
                    errors[order] = str(e)
                    log_lines.append(f'[FAIL] {order.name}: get_tracking_number - {e}')

            if not order_entries:
                continue

            entries_list = list(order_entries.values())

            # --- Step 2: create_shipping_document batch ---
            try:
                self._shopee_request(
                    'POST', self.shopee_path_create_shipping_document,
                    json={'order_list': entries_list},
                )
            except Exception as e:
                for order in order_entries:
                    errors[order] = f'create_shipping_document: {e}'
                    log_lines.append(f'[FAIL] {order.name}: create_shipping_document - {e}')
                continue

            # --- Step 3: poll get_shipping_document_result ---
            sn_to_order = {ent['order_sn']: o for o, ent in order_entries.items()}
            sn_to_entry = {ent['order_sn']: ent for ent in entries_list}
            pending_sns = set(sn_to_order)
            ready_entries = []

            for _ in range(10):
                time.sleep(3)
                poll_list = [sn_to_entry[sn] for sn in pending_sns]
                try:
                    result = self._shopee_request(
                        'POST', self.shopee_path_get_shipping_document_result,
                        json={'order_list': poll_list},
                    )
                except Exception as e:
                    log_lines.append(f'[WARN] poll get_shipping_document_result: {e}')
                    continue

                for item in (result.get('result_list') or []):
                    sn = item.get('order_sn')
                    if sn not in pending_sns:
                        continue
                    status = item.get('status')
                    if status == 'READY':
                        ready_entries.append(sn_to_entry[sn])
                        pending_sns.discard(sn)
                        log_lines.append(f'[OK] {sn_to_order[sn].name}: document READY.')
                    elif status == 'FAILED':
                        reason = item.get('fail_reason') or 'FAILED'
                        order = sn_to_order[sn]
                        errors[order] = reason
                        log_lines.append(f'[FAIL] {order.name}: document FAILED - {reason}')
                        pending_sns.discard(sn)

                if not pending_sns:
                    break

            for sn in pending_sns:
                order = sn_to_order[sn]
                errors[order] = 'Label không sẵn sàng sau 30 giây.'
                log_lines.append(f'[FAIL] {order.name}: timeout waiting for document.')

            if not ready_entries:
                continue

            # --- Step 4: download_shipping_document (binary response) ---
            try:
                ts = int(time.time())
                shop_id = int(self.shopee_shop_id)
                partner_id = int(self.api_key)
                path_dl = self.shopee_path_download_shipping_document
                sign = hmac.new(
                    self.api_secret.encode(),
                    f'{partner_id}{path_dl}{ts}{self.access_token}{shop_id}'.encode(),
                    hashlib.sha256,
                ).hexdigest()
                resp = requests.post(
                    self.host + path_dl,
                    json={'order_list': ready_entries},
                    params={
                        'shop_id': shop_id, 'access_token': self.access_token,
                        'partner_id': partner_id, 'sign': sign, 'timestamp': ts,
                    },
                    timeout=(5, 60),
                )
                if resp.status_code // 100 != 2:
                    raise ValueError(f'HTTP {resp.status_code}')
                content_type = resp.headers.get('Content-Type', '')
                if 'pdf' in content_type or 'octet-stream' in content_type:
                    pdf_data = resp.content
                else:
                    b64 = (resp.json().get('response') or {}).get('result')
                    if b64:
                        pdf_data = base64.b64decode(b64)
                    elif resp.content:
                        pdf_data = resp.content
                    else:
                        raise ValueError('Không lấy được PDF từ response.')

                chunk_reader = PdfReader(io.BytesIO(pdf_data))
                for page in chunk_reader.pages:
                    writer.add_page(page)

                ready_sns = {ent['order_sn'] for ent in ready_entries}
                for order, ent in order_entries.items():
                    if ent['order_sn'] in ready_sns and order not in errors:
                        log_lines.append(f'[OK] {order.name}: đã thêm nhãn vào PDF.')

            except Exception as e:
                ready_sns = {ent['order_sn'] for ent in ready_entries}
                for order, ent in order_entries.items():
                    if ent['order_sn'] in ready_sns:
                        errors[order] = f'download: {e}'
                        log_lines.append(f'[FAIL] {order.name}: download - {e}')

        if not writer.pages:
            return None, errors

        buf = io.BytesIO()
        writer.write(buf)
        return buf.getvalue(), errors

    # ------------------------------------------------------------------
    # Per-order hooks (kept for single-order retry)
    # ------------------------------------------------------------------

    def confirm_order_shipping(self, order):
        """Ship a single Shopee order (change status to READY_TO_SHIP → shipped).

        Flow:
          1. get_shipping_parameter → get pickup.address_id (required by ship_order)
          2. ship_order → with pickup payload if pickup method, else dropoff
        """
        if self.channel != 'shopee':
            return False
        if not order.shopee_id:
            self._log(name='Shopee confirm order', detail=f'Order {order.name}: thiếu shopee_id')
            return False

        shop_id = int(self.shopee_shop_id)
        partner_id = int(self.api_key)
        partner_key = self.api_secret.encode()
        access_token = self.access_token
        host = self.host

        def _sign(path):
            ts = int(time.time())
            sig = hmac.new(partner_key, f'{partner_id}{path}{ts}{access_token}{shop_id}'.encode(), hashlib.sha256).hexdigest()
            return ts, sig

        # Step 1: get_shipping_parameter to obtain pickup.address_id
        path_param = self.shopee_path_get_shipping_parameter
        timest, sign = _sign(path_param)
        get_params = {
            'shop_id': shop_id,
            'access_token': access_token,
            'partner_id': partner_id,
            'sign': sign,
            'timestamp': timest,
            'order_sn': order.shopee_id,
        }

        try:
            response = requests.get(host + path_param, params=get_params, timeout=(3, 30))
            data = response.json()
            if response.status_code // 100 != 2 or data.get('error'):
                self._log(
                    response=response,
                    name='Shopee confirm order: get_shipping_parameter',
                    detail=f'Order {order.name}: {data.get("message", data.get("error", ""))}',
                )
                return False
            pickup = (data.get('response') or {}).get('pickup')
        except requests.exceptions.Timeout:
            self._log(name='Shopee confirm order: get_shipping_parameter', detail=f'Timeout - order {order.name}')
            return False
        except Exception as e:
            self._log(
                python_exception=e,
                python_traceback=traceback.format_exc(),
                name='Shopee confirm order: get_shipping_parameter',
                detail=f'Order {order.name}',
            )
            return False

        # Step 2: ship_order with pickup.address_id if available, else dropoff
        path_ship = self.shopee_path_ship_order
        timest, sign = _sign(path_ship)
        body = {'order_sn': order.shopee_id}

        address_list = (pickup or {}).get('address_list', [])
        if address_list:
            address_id = address_list[0]['address_id']
            time_slot_list = address_list[0].get('time_slot_list', [])
            pickup_payload = {'address_id': address_id}
            if time_slot_list:
                pickup_payload['pickup_time_id'] = time_slot_list[0]['pickup_time_id']
            body['pickup'] = pickup_payload

        params = {
            'shop_id': shop_id,
            'access_token': access_token,
            'partner_id': partner_id,
            'sign': sign,
            'timestamp': timest,
        }
        try:
            response = requests.post(host + path_ship, json=body, params=params, timeout=(3, 30))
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

    def _shopee_request(self, method, path, *, params=None, json=None, timeout=(3, 30)):
        """Make a signed Shopee API call.

        Returns response['response'] dict on success.
        Raises ValueError with the API error message on failure.
        Network errors propagate as-is (requests.exceptions.*).
        """
        ts = int(time.time())
        shop_id = int(self.shopee_shop_id)
        partner_id = int(self.api_key)
        sign = hmac.new(
            self.api_secret.encode(),
            f'{partner_id}{path}{ts}{self.access_token}{shop_id}'.encode(),
            hashlib.sha256,
        ).hexdigest()
        full_params = {
            'shop_id': shop_id,
            'access_token': self.access_token,
            'partner_id': partner_id,
            'sign': sign,
            'timestamp': ts,
        }
        if params:
            full_params.update(params)
        response = requests.request(method, self.host + path, params=full_params, json=json, timeout=timeout)
        data = response.json()
        if response.status_code // 100 != 2 or data.get('error'):
            raise ValueError(data.get('message') or data.get('error') or f'HTTP {response.status_code}')
        return data.get('response') or {}

    def fetch_shipping_label(self, order):
        """Download the Shopee shipping label PDF for a single order.

        Used for single-order retry via action_retry_single.

        Flow:
          1. get_tracking_number          → must have a tracking number before creating doc
          2. create_shipping_document     → starts async doc generation
          3. get_shipping_document_result → poll until READY
          4. download_shipping_document   → returns binary PDF bytes
        """
        if self.channel != 'shopee':
            return b''
        if not order.shopee_id:
            raise ValueError(f'Order {order.name}: thiếu shopee_id')

        order_entry = {'order_sn': order.shopee_id}

        # Step 1: get_tracking_number
        tn_resp = self._shopee_request('GET', self.shopee_path_get_tracking_number, params={
            'order_sn': order.shopee_id,
        })
        tracking_number = tn_resp.get('tracking_number')
        if not tracking_number:
            raise ValueError(f'Order {order.name}: tracking_number chưa có, thử lại sau.')
        order_entry['tracking_number'] = tracking_number
        order.sudo().write({'tracking_number': tracking_number})

        # Step 2: create_shipping_document
        self._shopee_request('POST', self.shopee_path_create_shipping_document,
                             json={'order_list': [order_entry]})

        # Step 3: poll get_shipping_document_result (up to 10 × 3 s)
        for _ in range(10):
            time.sleep(3)
            result = self._shopee_request('POST', self.shopee_path_get_shipping_document_result,
                                          json={'order_list': [order_entry]})
            if (result.get('result_list') or [{}])[0].get('status') == 'READY':
                break
        else:
            raise ValueError(f'Order {order.name}: label không sẵn sàng sau 30 giây.')

        # Step 4: download_shipping_document (returns binary, not JSON)
        ts = int(time.time())
        shop_id = int(self.shopee_shop_id)
        partner_id = int(self.api_key)
        path_dl = self.shopee_path_download_shipping_document
        sign = hmac.new(
            self.api_secret.encode(),
            f'{partner_id}{path_dl}{ts}{self.access_token}{shop_id}'.encode(),
            hashlib.sha256,
        ).hexdigest()
        resp = requests.post(
            self.host + path_dl,
            json={'order_list': [order_entry]},
            params={
                'shop_id': shop_id, 'access_token': self.access_token,
                'partner_id': partner_id, 'sign': sign, 'timestamp': ts,
            },
            timeout=(5, 60),
        )
        if resp.status_code // 100 != 2:
            raise ValueError(f'Order {order.name}: HTTP {resp.status_code} khi tải nhãn.')
        content_type = resp.headers.get('Content-Type', '')
        if 'pdf' in content_type or 'octet-stream' in content_type:
            return resp.content
        try:
            import base64 as _b64
            b64 = (resp.json().get('response') or {}).get('result')
            if b64:
                return _b64.b64decode(b64)
        except Exception:
            pass
        if resp.content:
            return resp.content
        raise ValueError(f'Order {order.name}: không lấy được file PDF từ Shopee.')

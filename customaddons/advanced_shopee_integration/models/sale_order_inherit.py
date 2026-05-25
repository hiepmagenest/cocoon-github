import hashlib
import hmac
import json
import time
import traceback
import datetime

import pytz
import requests
from odoo import fields, models, api, _
from odoo.exceptions import UserError


class SaleOrderInherit(models.Model):
    _inherit = 'sale.order'

    shopee_id = fields.Char(copy=False)
    shopee_status = fields.Char(copy=False)
    shopee_package_number = fields.Char(copy=False)

    @api.constrains('shopee_id', 'channel_id')
    def _check_contrains_shopee_id(self):
        for rec in self:
            if rec.shopee_id:
                shopee_id = self.search([('shopee_id', '=', rec.shopee_id), ('id', '!=', rec.id), ('channel_id', '=', self.env.ref('advanced_marketplace_integration.channel_shopee').id)])
                if shopee_id:
                    raise UserError(_(f'Shopee id: {rec.shopee_id} already exists'))

    @api.depends('channel_id', 'shopee_status')
    def _compute_marketplace_status(self):
        super(SaleOrderInherit, self)._compute_marketplace_status()
        shopee_channel = self.env.ref('advanced_marketplace_integration.channel_shopee', raise_if_not_found=False)
        for order in self:
            if order.channel_id == shopee_channel:
                order.marketplace_status = order.shopee_status or order.marketplace_status

    def _cron_sync_order_from_shopee(self):
        CRON_TIME_LIMIT = 12 * 60
        start_time = time.perf_counter()
        time_zone = pytz.timezone('Asia/Singapore')
        shopee_config = self.env.ref('advanced_shopee_integration.shopee_config_data')
        access_token = shopee_config.access_token
        shop_id = int(shopee_config.shopee_shop_id)
        partner_id = int(shopee_config.api_key)
        tmp_partner_key = shopee_config.api_secret
        timest = int(time.time())
        path = shopee_config.shopee_path_get_order_list
        # path = '/api/v2/order/get_order_list'
        host = shopee_config.host
        tmp_base_string = "%s%s%s%s%s" % (partner_id, path, timest, access_token, shop_id)
        base_string = tmp_base_string.encode()
        partner_key = tmp_partner_key.encode()
        sign = hmac.new(partner_key, base_string, hashlib.sha256).hexdigest()
        #todo them case shopee_get_order_time_from va shopee_get_order_time_to cach nhau qua 15 ngay
        datetime_now = datetime.datetime.now(time_zone).replace(second=0, microsecond=0)
        if not shopee_config.shopee_get_order_time_from:
            shopee_config.shopee_get_order_time_from = (datetime_now + datetime.timedelta(minutes=-16)).isoformat()
        if not shopee_config.shopee_get_order_time_to:
            shopee_config.shopee_get_order_time_to = datetime_now.isoformat()

        time_from = int(datetime.datetime.fromisoformat(shopee_config.shopee_get_order_time_from).timestamp())
        time_to = int(datetime.datetime.fromisoformat(shopee_config.shopee_get_order_time_to).timestamp())
        url = host + path
        params = {
            "shop_id": shop_id,
            "time_range_field":'update_time',
            "access_token": access_token,
            "partner_id": partner_id,
            "time_from": time_from,
            "time_to": time_to,
            "sign": sign,
            "timestamp": timest,
            "order_status": "READY_TO_SHIP",
            "page_size": 100
        }
        headers = {"Content-Type": "application/json"}
        # kiem tra thoi diem chay cron co phai thoi gian trong qua khu khong?
        # neu van la thoi gian chay trong qua khu thi se update time_from va time_to cach nhau 14 ngay de dong bo he so ve
        # vi du time_to 2022 ma hien tai la 2024
        try:
            while datetime_now > datetime.datetime.fromisoformat(shopee_config.shopee_get_order_time_from):
                timest = int(time.time())
                tmp_base_string = "%s%s%s%s%s" % (partner_id, path, timest, access_token, shop_id)
                base_string = tmp_base_string.encode()
                partner_key = tmp_partner_key.encode()
                sign = hmac.new(partner_key, base_string, hashlib.sha256).hexdigest()
                params.update({
                    "time_from": int(datetime.datetime.fromisoformat(shopee_config.shopee_get_order_time_from).timestamp()),
                    "time_to": int(datetime.datetime.fromisoformat(shopee_config.shopee_get_order_time_to).timestamp()),
                    "timestamp": timest,
                    "sign": sign,
                })
                response = requests.get(url, params=params, headers=headers, timeout=(3,30))
                data = json.loads(response.content)
                error = data.get('error')
                if response.status_code//100 !=2:
                    return self.env['marketplace.api.log'].log_outgoing_request(response,
                                                             detail=f'Error api shopee status code: {response.status_code} with order:{error}',
                                                             name='Shopee get order', channel='shopee')

                if error:
                    return self.env['marketplace.api.log'].log_outgoing_request(response,
                                                             detail=f'Error api shopee: {error}',
                                                             name='Shopee get order', channel='shopee')

                lst_orders = []
                next_cursor = data.get('response').get('next_cursor')
                order_list = data.get('response').get('order_list')
                lst_orders.extend(order.get('order_sn') for order in order_list)
                # kiem tra xem con san pham khong = next cursor de tiep tuc goi api
                #todo check khi ma thoi gian api get_order_list qua 12p thi se k cap nhat dc het order
                while next_cursor:
                    params.update({
                        'cursor': next_cursor
                    })
                    response = requests.get(url, params=params, headers=headers, timeout=(3,30))
                    if response.status_code // 100 != 2:
                        return self.env['marketplace.api.log'].log_outgoing_request(response,
                                                                 detail=f'Error api shopee status code: {response.status_code}',
                                                                 name='Shopee get order', channel='shopee')

                    data = json.loads(response.content)
                    error = data.get('error')
                    if error:
                        return self.env['marketplace.api.log'].log_outgoing_request(response,
                                                                 detail=f'Error api shopee: {error}',
                                                                 name='Shopee get order', channel='shopee')

                    next_cursor = data.get('response').get('next_cursor')
                    order_list = data.get('response').get('order_list')
                    lst_orders.extend(order.get('order_sn') for order in order_list)
                self._create_shopee_order(lst_orders, shopee_config, partner_id, access_token, shop_id, tmp_partner_key,
                                          host, start_time, CRON_TIME_LIMIT, False)
                # cap nhat gia tri time de goi cho lan sau
                # do lech ngay hien tai vaf ngay update : time_delta
                # neu time_delta > 15phut(lon hon 900s) -> time_delta = min(time_delta, 14day)(1209600s) de time dong bo chay toi hien tai
                # vi api shopee chi cho time_delta max =15 ngay
                time_delta = (datetime_now - datetime.datetime.fromisoformat(shopee_config.shopee_get_order_time_to)).total_seconds()
                if time_delta > 0:
                    time_delta = min(time_delta, 1209600)
                    shopee_config.write({
                        'shopee_get_order_time_from': shopee_config.shopee_get_order_time_to,
                        'shopee_get_order_time_to': (datetime.datetime.fromisoformat(shopee_config.shopee_get_order_time_to) + datetime.timedelta(seconds=time_delta)).isoformat()
                    })
                    self.env.cr.commit()
                else:
                # neu la hien tai r thi update date_to va date_from lech nhau 20p cho dung thoi gian chay cron 15p neu co lo mat don nao
                    shopee_config.write({
                        'shopee_get_order_time_from':shopee_config.shopee_get_order_time_to, # lech 3p so voi hien tai de lay cac don dc tao trong luc dong bo ma k dc ghi nhan
                        'shopee_get_order_time_to':(datetime_now + datetime.timedelta(minutes=15)).isoformat()
                    })
                    self.env.cr.commit()
                    break
        except requests.exceptions.Timeout:
            return self.env['marketplace.api.log'].sudo().log_outgoing_request(detail=f'URL: {url}',
                                                                   name='Cannot connect to shopee sever!',
                                                                   channel='shopee')

        except Exception as e:
            return self.env['marketplace.api.log'].sudo().log_outgoing_request(python_exception=e,
                                                            python_traceback=traceback.format_exc(),
                                                            name='Shopee get order', channel='shopee',
                                                            detail='Error traceback api Shopee')

    def _cron_update_order_status_from_shopee(self):
        CRON_TIME_LIMIT = 12 * 60
        start_time = time.perf_counter()
        time_zone = pytz.timezone('Asia/Singapore')
        shopee_config = self.env.ref('advanced_shopee_integration.shopee_config_data')
        access_token = shopee_config.access_token
        shop_id = int(shopee_config.shopee_shop_id)
        partner_id = int(shopee_config.api_key)
        tmp_partner_key = shopee_config.api_secret
        timest = int(time.time())
        path = shopee_config.shopee_path_get_order_list
        # path = '/api/v2/order/get_order_list'
        host = shopee_config.host
        tmp_base_string = "%s%s%s%s%s" % (partner_id, path, timest, access_token, shop_id)
        base_string = tmp_base_string.encode()
        partner_key = tmp_partner_key.encode()
        sign = hmac.new(partner_key, base_string, hashlib.sha256).hexdigest()
        datetime_now = datetime.datetime.now(time_zone).replace(second=0, microsecond=0)
        if not shopee_config.shopee_update_order_time_from:
            shopee_config.shopee_update_order_time_from = (datetime_now + datetime.timedelta(minutes=-30)).isoformat()
        if not shopee_config.shopee_update_order_time_to:
            shopee_config.shopee_update_order_time_to =  datetime_now.isoformat()
        time_from = datetime.datetime.fromisoformat(shopee_config.shopee_update_order_time_from)
        time_to = datetime.datetime.fromisoformat(shopee_config.shopee_update_order_time_to)
        url = host + path
        params = {
            "shop_id": shop_id,
            "time_range_field": 'update_time',
            "access_token": access_token,
            "partner_id": partner_id,
            "time_from": int(time_from.timestamp()),
            "time_to": int(time_to.timestamp()),
            "sign": sign,
            "timestamp": timest,
            "page_size": 100,
            # "order_status": "CANCELLED",
        }
        headers = {"Content-Type": "application/json"}
        # kiem tra thoi diem chay cron co phai thoi gian trong qua khu khong?
        # neu van la thoi gian chay trong qua khu thi se update time_from va time_to cach nhau 14 ngay de dong bo het so ve
        # vi du time_to 2022 ma hien tai la 2024
        try:
            while datetime_now > time_from:
                if time.perf_counter() - start_time >= CRON_TIME_LIMIT:
                    shopee_config.write({
                        'shopee_update_order_time_from': time_from.isoformat(),
                        'shopee_update_order_time_to': time_to.isoformat(),
                    })
                    self.env.cr.commit()
                    return
                timest = int(time.time())
                tmp_base_string = "%s%s%s%s%s" % (partner_id, path, timest, access_token, shop_id)
                base_string = tmp_base_string.encode()
                partner_key = tmp_partner_key.encode()
                sign = hmac.new(partner_key, base_string, hashlib.sha256).hexdigest()
                params.update({
                    "time_from": int(time_from.timestamp()),
                    "time_to": int(time_to.timestamp()),
                    "timestamp": timest,
                    "sign": sign,
                })
                # 3 la thoi gian ket noi toi sever, 30 la thoi gian sever tra ve
                response = requests.get(url, params=params, headers=headers, timeout=(3, 30))
                data = json.loads(response.content)
                error = data.get('error')
                if response.status_code // 100 != 2:
                    return self.env['marketplace.api.log'].log_outgoing_request(response,
                                                             detail=f'Error api shopee status code: {response.status_code} with error: {error}',
                                                             name='API Shopee update order status', channel='shopee')


                if error:
                    return self.env['marketplace.api.log'].log_outgoing_request(response,
                                                             detail=f'Error api shopee: {error}',
                                                             name='API Shopee update order status', channel='shopee')

                next_cursor = data.get('response', {}).get('next_cursor')
                order_list = data.get('response', {}).get('order_list')
                lst_orders = []
                lst_orders.extend(order.get('order_sn') for order in order_list)
                # kiem tra xem con san pham khong = next cursor de tiep tuc goi api
                # todo check khi ma thoi gian api get_order_list qua 12p thi se k cap nhat dc het order
                while next_cursor:
                    params.update({
                        'cursor': next_cursor
                    })
                    response = requests.get(url, params=params, headers=headers, timeout=(3, 30))
                    if response.status_code // 100 != 2:
                        return self.env['marketplace.api.log'].log_outgoing_request(response,
                                                                 detail=f'Error api shopee status code: {response.status_code}',
                                                                 name='API Shopee update order status', channel='shopee')

                    data = json.loads(response.content)
                    error = data.get('error')
                    if error:
                        return self.env['marketplace.api.log'].log_outgoing_request(response,
                                                                 detail=f'Error api shopee: {error}',
                                                                 name='API Shopee update order status', channel='shopee')

                    next_cursor = data.get('response', {}).get('next_cursor')
                    order_list = data.get('response', {}).get('order_list')
                    lst_orders.extend(order.get('order_sn') for order in order_list)
                self._update_order_shopee_status(lst_orders, shopee_config, partner_id, access_token, shop_id,
                                                 tmp_partner_key, host, start_time, CRON_TIME_LIMIT)
                # cap nhat gia tri time de goi cho lan sau
                # do lech ngay hien tai vaf ngay update : time_delta
                # neu time_delta > 15phut(lon hon 900s) -> time_delta = min(time_delta, 14day)(1209600s) de time dong bo chay toi hien tai
                # vi api shopee chi cho time_delta max =15 ngay
                time_delta = (datetime_now - time_to).total_seconds()
                if time_delta > 0:
                    time_delta = min(time_delta, 1209600)
                    time_from = time_to
                    time_to = time_to + datetime.timedelta(seconds=time_delta)
                else:
                    # neu la hien tai r thi update date_to va date_from lech nhau 16p cho dung thoi gian chay cron 30p neu co lo mat don nao
                    time_from = datetime_now + datetime.timedelta(minutes=-15)
                    time_to = datetime_now + datetime.timedelta(minutes=15)
                    break
        except requests.exceptions.Timeout:
            return self.env['marketplace.api.log'].sudo().log_outgoing_request(detail=f'URL: {url}',
                                                                   name='Cannot connect to shopee sever!',
                                                                   channel='shopee')

        except Exception as e:
            return self.env['marketplace.api.log'].sudo().log_outgoing_request(python_exception=e,
                                                            python_traceback=traceback.format_exc(),
                                                            name='API Shopee update order status', channel='shopee',
                                                            detail='Error traceback api Shopee')
        shopee_config.write({
            'shopee_update_order_time_from': time_from.isoformat(),
            'shopee_update_order_time_to': time_to.isoformat(),
        })

    def _update_order_shopee_status(self, lst_orders, shopee_config, partner_id, access_token, shop_id, tmp_partner_key, host, start_time, CRON_TIME_LIMIT):
        lst_orders = list(set(lst_orders))
        for i in range(0, len(lst_orders), 50):
            orders = lst_orders[i:i + 50]
            order_sn_list = ','.join(orders)
            # path = '/api/v2/order/get_order_detail'
            path = shopee_config.shopee_path_get_order_detail
            timest = int(time.time())
            tmp_base_string = "%s%s%s%s%s" % (partner_id, path, timest, access_token, shop_id)
            base_string = tmp_base_string.encode()
            partner_key = tmp_partner_key.encode()
            sign = hmac.new(partner_key, base_string, hashlib.sha256).hexdigest()
            params = {
                "shop_id": shop_id,
                "access_token": access_token,
                "partner_id": partner_id,
                "sign": sign,
                "timestamp": timest,
                "order_sn_list": order_sn_list,
                "response_optional_fields": 'item_list,actual_shipping_fee,estimated_shipping_fee',
            }
            url = host + path
            headers = {"Content-Type": "application/json"}
            try:
                response = requests.get(url, params=params, headers=headers, timeout=(3, 30))
                if response.status_code // 100 != 2:
                    self.env['marketplace.api.log'].log_outgoing_request(response,
                                                             detail=f'Error api shopee status code: {response.status_code}',
                                                             name='API Shopee update order status', channel='shopee')
                    continue

                data = json.loads(response.content)
                error = data.get('error')
                if error:
                    self.env['marketplace.api.log'].log_outgoing_request(response,
                                                             detail=f'Error api shopee: {error}',
                                                             name='API Shopee update order status', channel='shopee')
                    continue

                order_list = data.get('response').get('order_list')
                invalid_shopee_order_id = []
                list_shopee_status_synced = []
                for order in order_list:
                    if time.perf_counter() - start_time >= CRON_TIME_LIMIT:
                        self.env.cr.commit()
                        return
                    shopee_id = order.get('order_sn')
                    shopee_status = order.get('order_status')
                    sale_order = self.search([('shopee_id', '=', shopee_id), ('channel_id', '=', self.env.ref('advanced_marketplace_integration.channel_shopee').id)])
                    if not sale_order:
                        invalid_shopee_order_id.append(shopee_id)
                        continue
                    if sale_order.shopee_status != shopee_status:
                        sale_order.write({
                            'shopee_status': shopee_status
                        })
                        detail = f'Order shopee id: {shopee_id} has been updated with status: {shopee_status}'
                        list_shopee_status_synced.append(detail)
                    # elif shopee_status == 'TO RETURN':
                    #     print('Processing on SAP')
                    try:
                        if shopee_status == 'CANCELLED' and sale_order.state != 'cancel':
                            self._cancel_order_and_create_picking_return(sale_order)
                    except Exception as e:
                        self.env['marketplace.api.log'].sudo().log_outgoing_request(python_exception=e,
                                                                        python_traceback=traceback.format_exc(),
                                                                        name='Failed create return pick, pack, out',
                                                                        channel='shopee',
                                                                        detail=f'Error traceback api shopee with order {sale_order.name}', )
                        continue
                    self.env.cr.commit()
                if invalid_shopee_order_id:
                    message = f'{len(invalid_shopee_order_id)} Error order does not exits: \n' + '\n'.join(invalid_shopee_order_id)
                    self.env['marketplace.api.log'].log_outgoing_request(response, detail=message, channel='shopee',
                                                             name='API Shopee update order status')
                if list_shopee_status_synced:
                    message = f'{len(list_shopee_status_synced)} Order shopee status synced: \n' + '\n'.join(list_shopee_status_synced)
                    self.env['marketplace.api.log'].log_outgoing_request(response, detail=message, channel='shopee', name='Successfully updated order shopee status')

            except requests.exceptions.Timeout:
                return self.env['marketplace.api.log'].sudo().log_outgoing_request(detail=f'URL: {url}', name='Cannot connect to shopee sever!', channel='shopee')
            except Exception as e:
                return self.env['marketplace.api.log'].sudo().log_outgoing_request(python_exception=e,
                                                                       python_traceback=traceback.format_exc(),
                                                                       name='API Shopee update order status',
                                                                       channel='shopee',
                                                                       detail='Error traceback api Shopee')

    def _create_shopee_order(self, lst_orders, shopee_config, partner_id, access_token, shop_id, tmp_partner_key, host, start_time, CRON_TIME_LIMIT, ignore_time_limit=None):
        lst_orders = list(set(lst_orders))
        time_zone = pytz.timezone('Asia/Singapore')
        for i in range(0, len(lst_orders), 50):
            orders = lst_orders[i:i + 50]
            order_sn_list = ','.join(orders)
            # path = '/api/v2/order/get_order_detail'
            path = shopee_config.shopee_path_get_order_detail
            timest = int(time.time())
            tmp_base_string = "%s%s%s%s%s" % (partner_id, path, timest, access_token, shop_id)
            base_string = tmp_base_string.encode()
            partner_key = tmp_partner_key.encode()
            sign = hmac.new(partner_key, base_string, hashlib.sha256).hexdigest()
            params = {
                "shop_id": shop_id,
                "access_token": access_token,
                "partner_id": partner_id,
                "sign": sign,
                "timestamp": timest,
                "order_sn_list": order_sn_list,
                "response_optional_fields": 'item_list,actual_shipping_fee,package_list,recipient_address,estimated_shipping_fee',
            }
            url = host + path
            headers = {"Content-Type": "application/json"}
            try:
                response = requests.get(url, params=params, headers=headers, timeout=(3, 30))
                data = json.loads(response.content)
                error = data.get('error')
                if response.status_code // 100 != 2:
                    self.env['marketplace.api.log'].log_outgoing_request(response,
                                                             detail=f'Error api shopee status code: {response.status_code} with error: {error}',
                                                             name='Shopee get order', channel='shopee')
                    continue
                if error:
                    self.env['marketplace.api.log'].log_outgoing_request(response,
                                                             detail=f'Error api shopee: {error}',
                                                             name='Shopee get order', channel='shopee')
                    continue

                order_list = data.get('response').get('order_list')

                # Create marketplace shipping if not exists
                shopee_config._create_marketplace_shipping_from_orders(order_list)

                for order in order_list:
                    if not ignore_time_limit and time.perf_counter() - start_time >= CRON_TIME_LIMIT:
                        self.env.cr.commit()
                        return
                    shopee_id = order.get('order_sn')
                    sale_order = self.search([('shopee_id', '=', shopee_id)])
                    if sale_order:
                        name_error = sale_order.mapped('name')
                        self.env['marketplace.api.log'].log_outgoing_request(response,
                                                                 detail=f'Error order already exits: {name_error}',
                                                                 name='Shopee get order', channel='shopee')
                        continue
                    order_lines = []
                    missing_barcodes = []
                    discount_amount = 0
                    # get discount shopee
                    discount_lines = []
                    discount_response = self.get_dicount_shopee(shopee_id, shopee_config, partner_id, access_token,shop_id, host, partner_key)
                    if discount_response:
                        discount_lines = discount_response.get('response').get('order_income', {}).get('items') if discount_response.get('response') else []
                    for line in order.get('item_list'):
                        sku = line.get('model_sku') or line.get('item_sku')
                        shopee_item_id = str(line.get('item_id'))
                        if sku:
                            product = self.env['product.product'].with_context(active_test=False).sudo().search( [('barcode', '=', sku)])
                        else:
                            product = self.env['product.product'].with_context(active_test=False).sudo().search([('shopee_item_id', '=', shopee_item_id)], limit=1)
                        if not product:
                            missing_barcodes.append(shopee_item_id)
                            continue
                        order_lines.append({
                            'product_id': product.id,
                            'product_uom_qty': line.get('model_quantity_purchased'),
                            # 'shopee_order_line_id': line.get('order_item_id'),
                            'price_unit': line.get('model_original_price'),
                        })
                    discount_line = next((item for item in discount_lines if item.get('item_id') == int(shopee_item_id)), None)
                    if discount_line:
                        discount = discount_line.get('discount_from_voucher_seller', 0)
                        discount_amount += discount
                        if discount > 0:
                            order_lines.append({
                                'name': f'Discount Shopee - f{product.name}',
                                'product_id': self.env.ref('advanced_marketplace_integration.default_discount_product_shopee').id,
                                'product_uom_qty': 1,
                                'price_unit': -1 * discount,
                            })

                    if missing_barcodes:
                        self.env['marketplace.api.log'].log_outgoing_request(response,
                                                                 name="Shopee get order",
                                                                 detail=f"The order shopee id: {shopee_id} cannot be created because error product: {missing_barcodes} does not exist in Odoo",
                                                                 channel='shopee')
                        continue

                    order_lines.append({
                        'product_id': self.env.ref('advanced_marketplace_integration.default_shipping_fee_product').id,
                        'product_uom_qty': 1,
                        'price_unit': order.get('estimated_shipping_fee')
                    })
                    # if discount_amount > 0:
                    #     order_lines.append({
                    #         'product_id': self.env.ref('odoo_popular.default_discount_product_shopee').id,
                    #         'product_uom_qty': 1,
                    #         'price_unit': -1 * discount_amount,
                    #     })
                    channel_create_date = order.get('create_time') or 0
                    val = {
                        'name': shopee_id,
                        'shopee_id': order.get('order_sn'),
                        'shopee_status': order.get('order_status'),
                        'partner_id': self.env.ref('advanced_shopee_integration.shopee_customer').id,
                        'order_line': [(0, 0, line) for line in order_lines],
                        'channel_id': self.env.ref('advanced_marketplace_integration.channel_shopee').id,
                        'shopee_package_number': order.get('package_list')[0].get('package_number') if order.get('package_list') else None,
                        'channel_create_date': datetime.datetime.fromtimestamp(channel_create_date),
                        'customer_name': order.get('recipient_address').get('name'),
                        'zip_code': order.get('recipient_address').get('zip_code')
                    }
                    sale_order = self.env['sale.order'].sudo().create(val)

                    # Link marketplace shipping to the sale order
                    package_list = order.get('package_list', [])
                    if package_list:
                        logistics_channel_id = str(package_list[0].get('logistics_channel_id', ''))
                        if logistics_channel_id:
                            marketplace_shipping = self.env['marketplace.shipping'].sudo().search([
                                ('shopee_logistics_channel_id', '=', logistics_channel_id)
                            ], limit=1)
                            if marketplace_shipping:
                                sale_order.marketplace_shipping_id = marketplace_shipping.id

                    sale_order.action_confirm()
                    #them log khi sync success
                    api_log = self.env['marketplace.api.log'].log_outgoing_request(record=sale_order,
                                                             name=f"Successfully synced order shopee",
                                                             detail=f"The order shopee id: {shopee_id} has been synced successfully",
                                                             channel='shopee')
                    api_log.request_body = str(order)
            except requests.exceptions.Timeout:
                return self.env['marketplace.api.log'].sudo().log_outgoing_request(detail=f'URL: {url}',
                                                                       name='Cannot connect to shopee sever!',
                                                                       channel='shopee')
            except Exception as e:
                return self.env['marketplace.api.log'].sudo().log_outgoing_request(python_exception=e,
                                                                       python_traceback=traceback.format_exc(),
                                                                       name='Shopee get order', channel='shopee',
                                                                       detail='Error traceback api Shopee')

    def get_dicount_shopee(self, shopee_id, shopee_config, partner_id, access_token, shop_id, host, partner_key):
        # get discount shopee
        # /api/v2/payment/get_escrow_detail
        path = shopee_config.shopee_path_get_discount
        timest = int(time.time())
        tmp_base_string = "%s%s%s%s%s" % (partner_id, path, timest, access_token, shop_id)
        base_string = tmp_base_string.encode()
        sign = hmac.new(partner_key, base_string, hashlib.sha256).hexdigest()
        params = {
            "shop_id": shop_id,
            "access_token": access_token,
            "partner_id": partner_id,
            "sign": sign,
            "timestamp": timest,
            "order_sn": shopee_id,
        }
        url = host + path
        headers = {"Content-Type": "application/json"}
        try:
            response = requests.get(url, params=params, headers=headers, timeout=(3, 30))
            data = json.loads(response.content)
            error = data.get('error')
            if response.status_code // 100 != 2 or error:
                self.env['marketplace.api.log'].log_outgoing_request(response,
                                                         detail=f'Error get discount shopee: {shopee_id} status code: {response.status_code} with error: {error}',
                                                         name='Shopee get order', channel='shopee')
                return []

            return data
        except requests.exceptions.Timeout:
            self.env['marketplace.api.log'].sudo().log_outgoing_request(detail=f'URL: {url}',
                                                            name='Cannot connect to shopee sever!',
                                                            channel='shopee')
            return []
        except Exception as e:
            self.env['marketplace.api.log'].sudo().log_outgoing_request(python_exception=e,
                                                            python_traceback=traceback.format_exc(),
                                                            name='Shopee get order', channel='shopee',
                                                            detail='Error traceback api Shopee')
            return []
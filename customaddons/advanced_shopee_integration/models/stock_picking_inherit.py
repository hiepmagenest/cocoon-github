import base64
import hashlib
import hmac
import json
import time
import traceback
import io
from pypdf import PdfReader, PdfWriter
import requests
from odoo import models, fields


class StockPickingInherit(models.Model):
    _inherit = "stock.picking"

    shopee_tracking_number = fields.Char()
    suggest_shipping_document_type = fields.Char()

    def _call_api_shopee_to_get_awb(self, sale_order):
        self.ensure_one()
        shopee_config = self.env.ref('advanced_shopee_integration.shopee_config_data').sudo()
        access_token = shopee_config.access_token
        shop_id = int(shopee_config.shopee_shop_id)
        partner_id = int(shopee_config.api_key)
        tmp_partner_key = shopee_config.api_secret
        timest = int(time.time())
        host = shopee_config.host
        #get shipping_parameter
        # path = '/api/v2/logistics/get_shipping_parameter'
        path = shopee_config.shopee_path_get_shipping_parameter
        tmp_base_string = "%s%s%s%s%s" % (partner_id, path, timest, access_token, shop_id)
        base_string = tmp_base_string.encode()
        partner_key = tmp_partner_key.encode()
        sign = hmac.new(partner_key, base_string, hashlib.sha256).hexdigest()
        if not self.shopee_tracking_number:
            message_error = ''
            params = {
                "shop_id": shop_id,
                "access_token": access_token,
                "partner_id": partner_id,
                "sign": sign,
                "timestamp": timest,
                "order_sn": sale_order.shopee_id,
                "package_number": sale_order.shopee_package_number
            }
            url = host + path
            headers = {"Content-Type": "application/json"}
            try:
                response = requests.request("GET", url, headers=headers, params=params)
                data = json.loads(response.text)
                error = data.get('error')
                if response.status_code // 100 != 2:
                    self.env['marketplace.api.log'].log_outgoing_request(response, record=sale_order,
                                                                    detail=f'Error api shopee status code: {response.status_code} with error: {error}, from Order: {sale_order.name}',
                                                                    name='Shopee fulfillment:API get_shipping_parameter', channel='shopee')
                    message_error = 'Failed to print AWB shopee!'
                    return message_error

                if error:
                    self.env['marketplace.api.log'].log_outgoing_request(response, record=sale_order,
                                                             detail=f'Error api shopee: {error}, from Order: {sale_order.name}',
                                                             name='Shopee fulfillment:API get_shipping_parameter', channel='shopee')
                    message_error = 'Failed to print AWB shopee!'
                    return message_error

                shipping_parameter = data.get('response')
                info_needed = shipping_parameter.get('info_needed')
                dropoff = shipping_parameter.get('dropoff')
                pickup = shipping_parameter.get('pickup')
                #tam thoi dang lay theo dia chi dau tien
                if pickup.get('address_list'):
                    address_id = pickup.get('address_list')[0].get('address_id') if pickup else None
                else:
                    self.env['marketplace.api.log'].log_outgoing_request(response, record=sale_order,
                                                             detail=f'Response Shopee have not contain address, from Order: {sale_order.name}',
                                                             name='Shopee fulfillment:API get_shipping_parameter',
                                                             channel='shopee')
                    message_error = 'Failed to print AWB shopee!'
                    return message_error
                pickup_time_id = pickup.get('address_list')[0].get('time_slot_list')[0].get('pickup_time_id') if pickup else None
            except Exception as e:
                self.env['marketplace.api.log'].sudo().log_outgoing_request(python_exception=e, record=sale_order,
                                                                       python_traceback=traceback.format_exc(),
                                                                       name='Shopee fulfillment:API get_shipping_parameter', channel='shopee',
                                                                       detail=f'Error traceback api Shopee, from Order: {sale_order.name}')
                message_error = 'Failed to print AWB shopee!'
                return message_error

            #get ship_order khoi tao hau can
            # path = '/api/v2/logistics/ship_order'
            path = shopee_config.shopee_path_ship_order
            payload = {
                "order_sn": sale_order.shopee_id,
                # "package_number": sale_order.shopee_package_number,
                "pickup": {
                    "address_id": address_id,
                    "pickup_time_id": pickup_time_id,
                    "tracking_number": ""
                }
            }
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
            }
            url = host + path
            headers = {"Content-Type": "application/json"}
            try:
                response = requests.request("POST", url, headers=headers, params=params, data=json.dumps(payload))
                data = json.loads(response.text)
                error = data.get('error')
                if response.status_code // 100 != 2:
                    self.env['marketplace.api.log'].log_outgoing_request(response, record=sale_order,
                                                                    detail=f'Error api shopee status code: {response.status_code} with error: {error}, from Order: {sale_order.name}',
                                                                    name='Shopee fulfillment:API ship_order', channel='shopee')

                message = data.get('message')
                if error:
                    self.env['marketplace.api.log'].log_outgoing_request(response, record=sale_order,
                                                             detail=f'Error api shopee: {message or error}, from Order: {sale_order.name}',
                                                             name='Shopee fulfillment:API ship_order', channel='shopee')
                #     return message or error

            except Exception as e:
                self.env['marketplace.api.log'].sudo().log_outgoing_request(python_exception=e, record=sale_order,
                                                                       python_traceback=traceback.format_exc(),
                                                                       name='Shopee fulfillment:API ship_order', channel='shopee',
                                                                       detail= f'Error traceback api Shopee, from Order: {sale_order.name}')
                message_error = 'Failed to print AWB shopee!'
                return message_error
            #get tracking number: tao nhan van chuyen: tracking có thể la rong vi ben t3 day ve nen goi khi nao co tracking ve thi thoi trong vong 5 phut
            # path = '/api/v2/logistics/get_tracking_number'
            path = shopee_config.shopee_path_get_tracking_number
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
                "order_sn": sale_order.shopee_id,
                "package_number": sale_order.shopee_package_number,
            }
            url = host + path
            headers = {"Content-Type": "application/json"}
            tracking_number = None
            try:
                response = requests.request("GET", url, headers=headers, params=params)
                data = json.loads(response.content)
                error = data.get('error')
                if response.status_code // 100 != 2:
                    self.env['marketplace.api.log'].log_outgoing_request(response, record=sale_order,
                                                                    detail=f'Error api shopee status code: {response.status_code} with error:{error}, from Order: {sale_order.name}',
                                                                    name='Shopee fulfillment:API get_tracking_number', channel='shopee')
                    message_error = 'Failed to print AWB shopee!'
                    return message_error

                if error:
                    self.env['marketplace.api.log'].log_outgoing_request(response, record=sale_order,
                                                                    detail=f'Error api shopee: {error}, from Order: {sale_order.name}',
                                                                    name='Shopee fulfillment:API get_tracking_number', channel='shopee')
                    message_error = 'Failed to print AWB shopee!'
                    return message_error

                tracking_number = data.get('response').get('tracking_number')
                self.shopee_tracking_number = tracking_number
            except Exception as e:
                self.env['marketplace.api.log'].sudo().log_outgoing_request(python_exception=e, record=sale_order,
                                                                       python_traceback=traceback.format_exc(),
                                                                       name='Shopee fulfillment:API get_tracking_number', channel='shopee',
                                                                       detail=f'Error traceback api Shopee, from Order: {sale_order.name}')
                message_error = 'Failed to print AWB shopee!'
                return message_error

            if not tracking_number:
                message_error = 'Failed to print Shopee AWB! The Packed does not have a tracking number yet. Please wait a few minutes and try again.'
                return message_error

        #get_shipping_document_parameter
        # path = '/api/v2/logistics/get_shipping_document_parameter'
        if self.shopee_tracking_number:
            path = shopee_config.shopee_path_get_shipping_document_parameter
            payload = json.dumps({
                "order_list": [
                    {
                        "order_sn": sale_order.shopee_id,
                        "package_number": sale_order.shopee_package_number
                    }
                ]
            })
            tmp_base_string = "%s%s%s%s%s" % (partner_id, path, timest, access_token, shop_id)
            base_string = tmp_base_string.encode()
            partner_key = tmp_partner_key.encode()
            sign = hmac.new(partner_key, base_string, hashlib.sha256).hexdigest()
            params = {
                "shop_id": shop_id,
                "access_token": access_token,
                "partner_id": partner_id,
                "sign": sign,
                "timestamp": timest
            }
            url = host + path
            headers = {"Content-Type": "application/json"}
            try:
                response = requests.request("POST", url, headers=headers, params=params, data=payload)
                data = json.loads(response.content)
                error = data.get('error')
                if response.status_code // 100 != 2:
                    self.env['marketplace.api.log'].log_outgoing_request(response, record=sale_order,
                                                                    detail=f'Error api shopee status code: {response.status_code} with error:{error}, from Order: {sale_order.name}',
                                                                    name='Shopee fulfillment:API get_shipping_document_parameter', channel='shopee')
                    message_error = 'Failed to print AWB shopee!'
                    return message_error

                if error:
                    self.env['marketplace.api.log'].log_outgoing_request(response, record=sale_order,
                                                                    detail=f'Error api shopee: {error}, from Order: {sale_order.name}',
                                                                    name='Shopee fulfillment:API get_shipping_document_parameter', channel='shopee')
                    message_error = 'Failed to print AWB shopee!'
                    return message_error

                result_list = data.get('response').get('result_list')[0]
                suggest_shipping_document_type = result_list.get('suggest_shipping_document_type')
                self.suggest_shipping_document_type = suggest_shipping_document_type
                selectable_shipping_document_type = result_list.get('selectable_shipping_document_type')
            except Exception as e:
                self.env['marketplace.api.log'].sudo().log_outgoing_request(python_exception=e, record=sale_order,
                                                                       python_traceback=traceback.format_exc(),
                                                                       name='Shopee fulfillment:API get_shipping_document_parameter', channel='shopee',
                                                                       detail=f'Error traceback api Shopee, from Order: {sale_order.name}')
                message_error = 'Failed to print AWB shopee!'
                return message_error

            #create shipping document
            # path = '/api/v2/logistics/create_shipping_document'
            path = shopee_config.shopee_path_create_shipping_document
            payload = {
                "order_list": [
                    {
                        "order_sn": sale_order.shopee_id,
                        "package_number": sale_order.shopee_package_number,
                        "tracking_number": self.shopee_tracking_number,
                        "shipping_document_type": suggest_shipping_document_type
                    }
                ]
            }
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
            }
            url = host + path
            headers = {"Content-Type": "application/json"}
            try:
                response = requests.request("POST", url, headers=headers, params=params, data=json.dumps(payload))
                data = json.loads(response.text)
                error = data.get('error')
                if response.status_code // 100 != 2:
                    self.env['marketplace.api.log'].log_outgoing_request(response,record=sale_order,
                                                                    detail=f'Error api shopee status code: {response.status_code} with error:{error}, from Order: {sale_order.name}',
                                                                    name='Shopee fulfillment:API create_shipping_document', channel='shopee')
                    message_error = 'Failed to print AWB shopee!'
                    return message_error

                if error:
                    fail_message = data.get('response').get('result_list')[0].get('fail_message')
                    self.env['marketplace.api.log'].log_outgoing_request(response,record=sale_order,
                                                                    detail=f'Error api shopee: {error} with message:{fail_message}, from Order: {sale_order.name}',
                                                                    name='Shopee fulfillment:API create_shipping_document', channel='shopee')
                    message_error = 'Failed to print AWB shopee!'
                    return message_error

            except Exception as e:
                self.env['marketplace.api.log'].sudo().log_outgoing_request(python_exception=e,record=sale_order,
                                                                       python_traceback=traceback.format_exc(),
                                                                       name='Shopee fulfillment:API create_shipping_document', channel='shopee',
                                                                       detail=f'Error traceback api Shopee, from Order: {sale_order.name}')
                message_error = 'Failed to print AWB shopee!'
                return message_error

            #get_shipping_document_result: sử dụng api này để lấy trạng thái của tác vụ chứng từ vận chuyển. chứng từ  chỉ có thể dowload khi trạng thái sẵn sàng
            # path = '/api/v2/logistics/get_shipping_document_result'
            path = shopee_config.shopee_path_get_shipping_document_result
            payload= {
                "order_list": [
                    {
                        "order_sn": sale_order.shopee_id,
                        "package_number": sale_order.shopee_package_number,
                    }
                ]
            }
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
            }
            url = host + path
            headers = {"Content-Type": "application/json"}
            try:
                response = requests.request("POST", url, headers=headers, params=params, data=json.dumps(payload))
                data = json.loads(response.text)
                error = data.get('error')
                if response.status_code // 100 != 2:
                    self.env['marketplace.api.log'].log_outgoing_request(response, record=sale_order,
                                                                    detail=f'Error api shopee status code: {response.status_code} with error:{error}, from Order: {sale_order.name}',
                                                                    name='Shopee fulfillment:API get_shipping_document_result', channel='shopee')
                    message_error = 'Failed to print AWB shopee!'
                    return message_error

                if error:
                    self.env['marketplace.api.log'].log_outgoing_request(response,record=sale_order,
                                                                    detail=f'Error api shopee: {error}, from Order: {sale_order.name}',
                                                                    name='Shopee fulfillment:API get_shipping_document_result', channel='shopee')
                    message_error = 'Failed to print AWB shopee!'
                    return message_error

            except Exception as e:
                self.env['marketplace.api.log'].sudo().log_outgoing_request(python_exception=e,record=sale_order,
                                                                       python_traceback=traceback.format_exc(),
                                                                       name='Shopee fulfillment:API get_shipping_document_result', channel='shopee',
                                                                       detail=f'Error traceback api Shopee, from Order: {sale_order.name}')
                message_error = 'Failed to print AWB shopee!'
                return message_error

            #get awb: dowload awb
            # path = '/api/v2/logistics/download_shipping_document'
            path = shopee_config.shopee_path_download_shipping_document
            payload = {
                "shipping_document_type": suggest_shipping_document_type,
                "order_list": [
                    {
                        "order_sn": sale_order.shopee_id,
                        "package_number": sale_order.shopee_package_number,
                    }
                ]
            }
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
            }
            url = host + path
            headers = {"Content-Type": "application/json"}
            max_retries = 5
            retries = 0
            try:
                while retries < max_retries:
                    retries += 1
                    response = requests.request("POST", url, headers=headers, params=params, data=json.dumps(payload))
                    if response.status_code // 100 != 2:
                        self.env['marketplace.api.log'].log_outgoing_request(response,record=sale_order,
                                                                        detail=f'Error api shopee status code: {response.status_code}, from Order: {sale_order.name}',
                                                                        name='Shopee fulfillment:API download_shipping_document', channel='shopee')
                        message_error = 'Shopee failed to generate the AWB. Please try again after 30 minutes.'
                        return message_error
                    try:
                        data = json.loads(response.text)
                        error = data.get('error')
                        if error:
                            self.env['marketplace.api.log'].log_outgoing_request(response,record=sale_order,
                                                                    detail=f'Error api shopee: {error}, from Order: {sale_order.name}',
                                                                    name='Shopee fulfillment:API download_shipping_document', channel='shopee')
                            message_error = 'Shopee failed to generate the AWB. Please try again after 30 minutes.'
                            return message_error
                    except:
                        response_file = response.content
                        reader = PdfReader(io.BytesIO(response_file))
                        writer = PdfWriter()
                        label_qty = self.label_qty or 1
                        for rec in range(label_qty):
                            for page in reader.pages:
                                writer.add_page(page)
                        output_stream = io.BytesIO()
                        writer.write(output_stream)
                        output_stream.seek(0)
                        pdf_data = base64.b64encode(output_stream.read())
                        # create attachment
                        attachment_obj = self.env['ir.attachment'].sudo()
                        attachment_id = attachment_obj.search([('res_model', '=', self._name), ('res_id', '=', self.id)])
                        if not attachment_id:
                            # noinspection PyTypeChecker
                            attachment_id = attachment_obj.create({
                                'name': f"Shipping Label Shopee {self.name}",
                                'datas': pdf_data,
                                'type': 'binary',
                                'res_model': self._name,
                                'res_id': self.id,
                                'mimetype': 'application/pdf',
                            })
                        else:
                            attachment_id.write({
                                'datas': pdf_data,
                            })
                        self.attachment_id_awb = attachment_id.id
                        #check file pdf < 2.5kb
                        if len(pdf_data) > 2500:
                            break
                        time.sleep(2)
                if retries >= max_retries:
                    self.env['marketplace.api.log'].log_outgoing_request(response,record=sale_order,
                                                             detail=f'Failed to download file AWB, Please try again after 30 minutes, from Order: {sale_order.name}',
                                                             name='Shopee fulfillment:API download_shipping_document',
                                                             channel='shopee')
                    message_error = 'Shopee failed to generate the AWB. Please try again after 30 minutes.'
                    return message_error
                # self.env['marketplace.api.log'].log_outgoing_request(response,
                #                                          detail=f'Get shipping lable shopee successfully, from order: {sale_order.name}',
                #                                          name='Success shopee fulfillment',
                #                                          channel='shopee')

            except Exception as e:
                self.env['marketplace.api.log'].sudo().log_outgoing_request(python_exception=e,record=sale_order,
                                                                       python_traceback=traceback.format_exc(),
                                                                       name='Shopee fulfillment:API download_shipping_document', channel='shopee',
                                                                       detail=f'Error traceback api Shopee, from order: {sale_order.name}')
                message_error = 'Failed to print AWB shopee!'
                return message_error


    def button_validate(self):
        warehouse = self.env['stock.warehouse'].sudo().search([])
        number_label = self.env.context.get('custom_qty', 1)
        if number_label > 1:
            self.label_qty = number_label
        picks_to_get_awb = self.filtered(lambda picking:
                                         picking.picking_type_id.id in warehouse.mapped('pack_type_id').ids
                                         and picking.state != 'done'
                                         # day la nhung packing hoan tra hang khi huy hang nen k can check call api
                                         and not picking.return_id)
        for picking in picks_to_get_awb:
            if picking.sale_id.sudo().channel_id.id == self.env.ref('advanced_marketplace_integration.channel_shopee').id:
                if picking.sale_id.sudo().shopee_status in ['READY_TO_SHIP', 'PROCESSED']:
                    message_error = self.sudo()._call_api_shopee_to_get_awb(picking.sale_id.sudo())
                    if message_error:
                        return {
                            'type': 'ir.actions.client',
                            'tag': 'display_notification',
                            'params': {
                                'title': "Error",
                                'message': message_error,
                                'sticky': False,
                                'type': 'danger',
                            }
                        }
                    picking.sale_id.sudo().shopee_status = 'PROCESSED'
                else:
                    return {
                        'type': 'ir.actions.client',
                        'tag': 'display_notification',
                        'params': {
                            'title': "Error",
                            'message': 'Failed to print AWB shopee!',
                            'sticky': False,
                            'type': 'danger',
                        }
                    }

        res = super().button_validate()
        # for pick in picks_to_get_awb:
        #     if pick.state == 'done':
        #         out = pick._get_next_transfers()
        #         if out.state != 'done':
        #             out.button_validate()
        return res

    def button_get_awb(self):
        ids = self.env.context.get('active_ids')
        self = self.env['stock.picking'].browse(ids)
        for rec in self.filtered(lambda do: do.state == 'done' and do.sale_id and do.sale_id.channel_id.id == self.env.ref('advanced_marketplace_integration.channel_shopee').id):
            # self.ensure_one()
            shopee_config = self.env.ref('advanced_shopee_integration.shopee_config_data').sudo()
            access_token = shopee_config.access_token
            shop_id = int(shopee_config.shopee_shop_id)
            partner_id = int(shopee_config.api_key)
            tmp_partner_key = shopee_config.api_secret
            timest = int(time.time())
            host = shopee_config.host
            path = shopee_config.shopee_path_get_shipping_parameter
            tmp_base_string = "%s%s%s%s%s" % (partner_id, path, timest, access_token, shop_id)
            base_string = tmp_base_string.encode()
            partner_key = tmp_partner_key.encode()
            sign = hmac.new(partner_key, base_string, hashlib.sha256).hexdigest()
            path = shopee_config.shopee_path_download_shipping_document
            payload = {
                "shipping_document_type": rec.suggest_shipping_document_type,
                "order_list": [
                    {
                        "order_sn": rec.sale_id.shopee_id,
                        "package_number": rec.sale_id.shopee_package_number,
                    }
                ]
            }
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
            }
            url = host + path
            headers = {"Content-Type": "application/json"}
            max_retries = 5
            retries = 0
            try:
                while retries < max_retries:
                    retries += 1
                    response = requests.request("POST", url, headers=headers, params=params, data=json.dumps(payload))
                    if response.status_code // 100 != 2:
                        self.env['marketplace.api.log'].log_outgoing_request(response,
                                                                 detail=f'Error api shopee status code: {response.status_code}, from Order: {rec.sale_id.name}',
                                                                 name='Shopee fulfillment:API download_shipping_document',
                                                                 channel='shopee')
                        message_error = 'Failed to print AWB shopee!'
                        return message_error

                    response_file = response.content
                    pdf_data = base64.b64encode(response_file)
                    # create attachment
                    attachment_obj = self.env['ir.attachment'].sudo()
                    attachment_id = attachment_obj.search([('res_model', '=', self._name), ('res_id', '=', self.id)])
                    if not attachment_id:
                        # noinspection PyTypeChecker
                        attachment_id = attachment_obj.create({
                            'name': f"Shipping Label Shopee {self.name}",
                            'datas': pdf_data,
                            'type': 'binary',
                            'res_model': self._name,
                            'res_id': self.id,
                            'mimetype': 'application/pdf',
                        })
                    else:
                        attachment_id.write({
                            'datas': pdf_data,
                        })
                    self.attachment_id_awb = attachment_id.id
                    # check file pdf < 2.5kb
                    if len(pdf_data) > 2500:
                        break
                if retries >= max_retries:
                    self.env['marketplace.api.log'].log_outgoing_request(response,
                                                             detail=f'Failed to download file AWB, file too small, from Order: {rec.sale_id.name}',
                                                             name='Shopee fulfillment:API download_shipping_document',
                                                             channel='shopee')
                    message_error = 'Failed to download AWB shopee!'
                    return message_error

            except Exception as e:
                self.env['marketplace.api.log'].sudo().log_outgoing_request(python_exception=e,
                                                                python_traceback=traceback.format_exc(),
                                                                name='Shopee fulfillment:API download_shipping_document',
                                                                channel='shopee',
                                                                detail=f'Error traceback api Shopee, from Order: {rec.sale_id.name}')
                message_error = 'Failed to print AWB shopee!'
                return message_error

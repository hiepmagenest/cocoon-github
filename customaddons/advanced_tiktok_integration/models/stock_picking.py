import base64
import json
import time
import traceback
import requests

from odoo import models, fields


class StockPicking(models.Model):
    _inherit = "stock.picking"

    def call_api_tiktok_to_get_awb(self, sale_order=None):
        self.ensure_one()
        #Ship Package
        if not sale_order.tiktok_package_id:
            return 'TikTok Package ID is missing!'

        tiktok_account = self.env.ref('advanced_tiktok_integration.tiktok_config_data').sudo()
        tiktok_ship_package_path = tiktok_account.tiktok_ship_package_path.format(package_id=sale_order.tiktok_package_id)
        url = tiktok_account.host + tiktok_ship_package_path
        headers = {
            "Content-Type": "application/json",
            "x-tts-access-token": tiktok_account.access_token,
        }
        params = {
            'app_key': tiktok_account.api_key,
            'shop_cipher': tiktok_account.tiktok_shop_cipher,
            'shop_id': tiktok_account.tiktok_shop_id,
            'version': '202309',
            'timestamp': str(int(time.time())),
        }
        body = {
            "handover_method": "PICKUP"
            #todo can check lai site singaproe
            # "start_time": "1234567890",
            # "end_time": "1234567890",
        }
        payload = json.dumps(body)
        request_option = {
            "qs": params,
            "uri": tiktok_ship_package_path,
            "headers": headers,
            "body": body,
        }
        sign = tiktok_account.generate_sign(request_option=request_option, app_secret=tiktok_account.api_secret)
        params["sign"] = sign
        try:
            response = requests.request("POST", url, headers=headers, data=payload, params=params)
            if response.status_code // 100 != 2:
                tiktok_account._log(
                    response,
                    detail=f'Error api TikTok status code: {response.status_code}, from Order: {sale_order.name}',
                    name='TikTok fulfillment:API ship_package',
                    record=sale_order,
                )
                return 'Failed to call TikTok API to ship package!'
            response_data = response.json()
            if response_data.get('code') != 0:
                tiktok_account._log(response,
                    detail=f'Error api TikTok response data: {response_data}, from Order: {sale_order.name}',
                    name='TikTok fulfillment:API ship_package',
                    record=sale_order,
                )
                return 'Failed to call TikTok API to ship package!'
            tiktok_account._log(response,
                detail=f'Successfully called TikTok API to ship package, from Order: {sale_order.name}',
                name='TikTok fulfillment:API ship_package',
                record=sale_order,
            )
            #process response_data to get tracking number and awb
        except Exception as e:
            tiktok_account._log(python_exception=e,
                                                            python_traceback=traceback.format_exc(),
                                                            name='TikTok fulfillment:API ship_package',
                                                            record=sale_order,
                                                            detail=f'Error traceback api TikTok, from Order: {sale_order.name}')
            return 'Failed to call TikTok API to ship package!'

        #GET AWB
        # uri = '/fulfillment/202309/packages/{package_id}/shipping_documents'.format(package_id=sale_order.tiktok_package_id)
        uri = tiktok_account.tiktok_shipping_document_path.format(package_id=sale_order.tiktok_package_id)
        params = {
            'app_key': tiktok_account.api_key,
            'document_format': 'PDF',
            'document_size': 'A6',
            'document_type': 'SHIPPING_LABEL',
            'shop_cipher': tiktok_account.tiktok_shop_cipher,
            'shop_id': tiktok_account.tiktok_shop_id,
            'version': '202309',
            'timestamp': str(int(time.time())),
        }
        request_option = {
            "qs": params,
            "uri": uri,
            "headers": headers,
            "body": {},
        }
        url = tiktok_account.host + uri
        sign = tiktok_account.generate_sign(request_option=request_option, app_secret=tiktok_account.api_secret)
        params["sign"] = sign
        try:
            response = requests.request("GET", url, headers=headers, data=payload, params=params)
            if response.status_code // 100 != 2:
                tiktok_account._log(response,
                                                         detail=f'Error api TikTok status code: {response.status_code}, from Order: {sale_order.name}',
                                                         name='TikTok fulfillment:API get_shipping_documents',
                                                         record=sale_order)
                return 'Failed to call TikTok API to get AWB!'
            response_data = response.json()
            if response_data.get('code') != 0:
                tiktok_account._log(response,
                                                         detail=f'Error api TikTok response data: {response_data}, from Order: {sale_order.name}',
                                                         name='TikTok fulfillment:API get_shipping_documents',
                                                         record=sale_order,
                )
                return 'Failed to call TikTok API to get AWB!'
            tiktok_account._log(response,
                                                     detail=f'Successfully called TikTok API to get AWB, from Order: {sale_order.name}',
                                                     name='TikTok fulfillment:API get_shipping_documents',
                                                     record=sale_order,
                                                     )
            doc_url = response_data.get('data', {}).get('doc_url')
            if doc_url:
                #download file from doc_url
                doc_response = requests.get(doc_url)
                if doc_response.status_code // 100 != 2:
                    tiktok_account._log(doc_response,
                                                             detail=f'Error downloading AWB from TikTok, status code: {doc_response.status_code}, from Order: {sale_order.name}',
                                                             name='TikTok fulfillment:API download_shipping_document',
                                                             record=sale_order,
                                                             )
                    return 'Failed to download AWB from TikTok!'
                tiktok_account._log(detail=f'Successfully downloaded AWB from TikTok, from Order: {sale_order.name}',
                                                         name='TikTok fulfillment:API download_shipping_document',
                                                         record=sale_order,
                                                         )
                pdf_data = base64.b64encode(doc_response.content)
                # create attachment
                attachment_obj = self.env['ir.attachment'].sudo()
                attachment_id = attachment_obj.search([('res_model', '=', self._name), ('res_id', '=', self.id)])
                if not attachment_id:
                    attachment_id = attachment_obj.create([{
                        'name': f"Shipping Label TikTok {self.name}",
                        'datas': pdf_data,
                        'type': 'binary',
                        'res_model': self._name,
                        'res_id': self.id,
                        'mimetype': 'application/pdf',
                    }])
                else:
                    attachment_id.write({
                        'datas': pdf_data,
                    })
                self.attachment_id_awb = attachment_id.id
            else:
                tiktok_account._log(response,
                                                         detail=f'No document_url in TikTok response data: {response_data}, from Order: {sale_order.name}',
                                                         name='TikTok fulfillment:API get_shipping_documents',
                                                         record=sale_order,
                                                         )


        except Exception as e:
            tiktok_account._log(python_exception=e,
                                                            python_traceback=traceback.format_exc(),
                                                            name='TikTok fulfillment:API get_shipping_documents',
                                                            record=sale_order,
                                                            detail=f'Error traceback api TikTok, from Order: {sale_order.name}')
            return 'Failed to call TikTok API to get AWB!'

    def button_validate(self):
        warehouse = self.env['stock.warehouse'].sudo().search([])
        picks_to_get_awb = self.filtered(lambda picking:
                                         picking.picking_type_id.id in warehouse.mapped('pack_type_id').ids
                                         and picking.state != 'done'
                                         # day la nhung packing hoan tra hang khi huy hang nen k can check call api
                                         and not picking.return_id)
        for picking in picks_to_get_awb:
            if picking.sale_id and picking.sale_id.channel_id:
                if picking.sale_id.channel_id.id == self.env.ref('advanced_marketplace_integration.channel_tiktok').id:
                    #todo sua lai sau khi co sync order
                    # if picking.sale_id.sudo().tikok_order_status == 'AWAITING_SHIPMENT':
                    message_error = picking.sudo().call_api_tiktok_to_get_awb(picking.sale_id)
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
            # else:
            #     return {
            #         'type': 'ir.actions.client',
            #         'tag': 'display_notification',
            #         'params': {
            #             'title': "Error",
            #             'message': 'Failed to print AWB TikTok!',
            #             'sticky': False,
            #             'type': 'danger',
            #         }
            #     }
        res = super().button_validate()
        # for pick in picks_to_get_awb:
        #     if pick.state == 'done':
        #         out = pick._get_next_transfers()
        #         if out.state != 'done':
        #             out.button_validate()
        return res

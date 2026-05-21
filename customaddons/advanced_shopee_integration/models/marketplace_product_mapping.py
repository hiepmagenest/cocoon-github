from odoo import fields, models, api, _
from odoo.exceptions import ValidationError
import time
import hmac
import hashlib
import requests
import traceback


class MarketplaceProductMapping(models.Model):
    _inherit = 'marketplace.product.mapping'

    need_sync_to_shoppe = fields.Boolean(related='product_id.need_sync_to_shoppe', string="Need Sync To Shopee", store=True)
    shopee_item_model_id = fields.Char(related='product_id.shopee_item_model_id', string='Shopee Item Model ID', readonly=0, store=True)
    shopee_item_id = fields.Char(related='product_id.shopee_item_id', string="Shopee Item ID", readonly=0, store=True)
    last_synced_to_shopee = fields.Datetime(related='product_id.last_synced_to_shopee', string="Last Synced To Shopee", readonly=0, store=True)
    shopee_error_count = fields.Integer(string="Shopee Error Count")


    # Override method button_push_price to Shopee
    def _push_price_to_shopee(self):
        # Gom tất cả lỗi validation trước khi raise
        errors = []
        if not self.shopee_item_id:
            errors.append(_('- Shopee Item ID chưa được thiết lập.'))
        if not self.shopee_item_model_id:
            errors.append(_('- Shopee Item Model ID chưa được thiết lập.'))
        if self.final_price <= 0:
            errors.append(_('- Giá đẩy lên sàn phải lớn hơn 0.'))
        if errors:
            raise ValidationError(
                _('Sản phẩm [%s] không thể đẩy giá lên Shopee:\n') % self.name + '\n'.join(errors)
            )

        shopee_config = self.env.ref('advanced_shopee_integration.shopee_config_data').sudo()
        access_token = shopee_config.access_token
        shop_id = int(shopee_config.shopee_shop_id)
        partner_id = int(shopee_config.api_key)
        timest = int(time.time())
        host = shopee_config.host
        path = shopee_config.shopee_update_price_path
        # path = '/api/v2/product/update_price'
        payload = {
            "item_id": int(self.shopee_item_id),
            "price_list": [{
                "model_id": int(self.shopee_item_model_id),
                "original_price": self.final_price,
            }]
        }
        tmp_base_string = "%s%s%s%s%s" % (partner_id, path, timest, access_token, shop_id)
        sign = hmac.new(shopee_config.api_secret.encode(), tmp_base_string.encode(), hashlib.sha256).hexdigest()
        url = host + path
        parameters = {
            "partner_id": partner_id,
            "timestamp": timest,
            "access_token": access_token,
            "shop_id": shop_id,
            "sign": sign,
        }
        try:
            response = requests.post(url, params=parameters, json=payload,
                                     headers={'Content-Type': 'application/json'}, timeout=(3, 30))
            result = response.json()
            error = result.get('error')
            if response.status_code // 100 != 2:
                self.env['marketplace.api.log'].log_outgoing_request(response, record=self,
                                                                     detail=f'Update Price Shopee - Failed status code: {response.status_code} with error: {error}',
                                                                     name='Update Price Shopee - Error',
                                                                     channel='shopee')
            if not error:
                self.env['marketplace.api.log'].log_outgoing_request(
                    response=response,
                    name='Update Price Shopee - Success',
                    detail='Đẩy giá %s cho sản phẩm %s thành công.' % (self.final_price, self.name),
                    record=self,
                    channel='Shopee',
                )
            else:
                self.env['marketplace.api.log'].log_outgoing_request(
                    response=response,
                    name='Update Price Shopee - Error',
                    detail='Lỗi: %s | %s' % (result.get('error'), result.get('message', '')),
                    record=self,
                    channel='Shopee',
                )
                raise ValidationError(
                    _('Shopee API lỗi khi cập nhật giá sản phẩm [%s]:\n%s - %s')
                    % (self.name, result.get('error'), result.get('message', ''))
                )
        except ValidationError:
            raise
        except Exception as e:
            self.env['marketplace.api.log'].log_outgoing_request(
                name='Update Price Shopee - Exception',
                detail=str(e),
                record=self,
                channel='Shopee',
                python_exception=e,
                python_traceback=traceback.format_exc(),
            )
            raise ValidationError(
                _('Lỗi kết nối Shopee khi cập nhật giá sản phẩm [%s]:\n%s') % (self.name, str(e))
            )

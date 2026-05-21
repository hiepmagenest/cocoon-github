import time
import hashlib
import hmac
import json
import requests

from odoo import fields, models, _
from odoo.exceptions import ValidationError


class MarketplaceProductMapping(models.Model):
    _inherit = 'marketplace.product.mapping'

    tiktok_item_id = fields.Char(
        related='product_id.tiktok_item_id',
        string='TikTok Item ID',
        readonly=0,
        store=True
    )
    tiktok_sku_id = fields.Char(
        related='product_id.tiktok_sku_id',
        string="Tiktok SKU ID",
        readonly=0,
        store=True
    )
    need_sync_to_tiktok = fields.Boolean(
        related='product_id.need_sync_to_tiktok',
        string="Need to Sync to Tiktok",
        default=False,
        readonly=0,
        store=True
    )
    last_synced_to_tiktok = fields.Datetime(
        related='product_id.last_synced_to_tiktok',
        string='Last synced to Tiktok',
        copy=False,
        readonly=0,
        store=True
    )
    tiktok_update_inventory_count = fields.Integer(
        string="Tiktok Update Inventory Count",
        related='product_id.tiktok_update_inventory_count',
        readonly=0,
        store=True
    )

    # Override button_push_price to handle TikTok
    def _push_price_to_tiktok(self):
        error = []
        if not self.tiktok_item_id:
            error.append(_('Sản phẩm %s chưa có TikTok Item ID.') % self.product_id.name)
        if not self.tiktok_sku_id:
            error.append(_('Sản phẩm %s chưa có TikTok SKU ID.') % self.product_id.name)
        if self.final_price <= 0:
            error.append(_('Giá đẩy lên TikTok phải lớn hơn 0.'))
        if error:
            raise ValidationError('\n'.join(error))
        tiktok_config = self.env.ref('advanced_tiktok_integration.tiktok_config_data').sudo()
        uri = tiktok_config.tiktok_update_price_path.format(product_id=self.tiktok_item_id)
        # uri = '/product/202309/products/{product_id}/prices/update'.format(product_id=self.tiktok_item_id)
        host = tiktok_config.host
        access_token = tiktok_config.access_token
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
                    "id": self.tiktok_sku_id,
                    "price": {
                        "currency": "VND",
                        "amount": str(int(self.final_price)),
                        "sale_price": str(int(self.final_price)),
                    }
                }
            ]
        }
        request_option = {
            "qs": params,
            "headers": {"content-type": "application/json"},
            "uri": uri,
            "body": body,
        }
        sign = tiktok_config.generate_sign(request_option=request_option, app_secret=tiktok_config.api_secret)
        params["sign"] = sign
        url = host + uri
        try:
            response = requests.post(url=url, params=params, headers=headers, json=body)
            response_data = response.json()
            if response.status_code // 100 != 2 or response_data.get('code') != 0:
                raise ValidationError(
                    _('Đẩy giá lên TikTok thất bại cho sản phẩm %s: %s') % (
                        self.product_id.name, response_data.get('message', ''))
                )
        except ValidationError:
            raise
        except Exception as e:
            raise ValidationError(
                _('Lỗi khi đẩy giá lên TikTok cho sản phẩm %s: %s') % (self.product_id.name, str(e))
            )
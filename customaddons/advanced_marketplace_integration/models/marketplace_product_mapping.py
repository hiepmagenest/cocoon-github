from odoo import fields, models, api, _
from odoo.exceptions import ValidationError


class MarketplaceProductMapping(models.Model):
    _name = 'marketplace.product.mapping'
    _description = 'Marketplace Product Mapping'
    _rec_name = 'create_date'

    name = fields.Char(related='product_id.name', string='Product Name', store=True)
    product_id = fields.Many2one('product.product', string='Product', ondelete='cascade')
    channel_id = fields.Many2one('marketplace.channel', string='Channel')
    # Product info (related)
    barcode = fields.Char(related='product_id.barcode', string='Barcode')
    default_code = fields.Char(related='product_id.default_code', string='Internal Reference')
    list_price = fields.Float(related='product_id.list_price', string='Giá gốc')
    standard_price = fields.Float(related='product_id.standard_price', string='Cost')
    qty_available = fields.Float(related='product_id.qty_available', string='On Hand')
    active = fields.Boolean(related='product_id.active', string='Active', store=True)
    is_send_activity = fields.Boolean(string='Is Send Activity', default=False, help='Indicates if the product mapping has been sent to the marketplace')

    # Price fields
    channel_price_type = fields.Selection([
        ('fixed', 'Giá cố định'),
        ('percent', 'Giảm % từ giá gốc'),
        ('pricelist', 'Theo Pricelist'),
    ], string='Loại giá', default='fixed', required=True)
    channel_price = fields.Float(string='Giá kênh', digits='Product Price')
    discount_percent = fields.Float(string='% Giảm', digits=(5, 2))
    pricelist_id = fields.Many2one('product.pricelist', string='Pricelist')
    final_price = fields.Float(string='Giá đẩy lên sàn', compute='_compute_final_price', store=True, digits='Product Price')


    @api.depends('channel_price_type', 'channel_price', 'discount_percent', 'pricelist_id', 'product_id', 'list_price')
    def _compute_final_price(self):
        for rec in self:
            if rec.channel_price_type == 'fixed':
                rec.final_price = rec.channel_price
            elif rec.channel_price_type == 'percent':
                rec.final_price = rec.list_price * (1 - rec.discount_percent / 100)
            elif rec.channel_price_type == 'pricelist':
                pricelist = rec.pricelist_id or rec.channel_id.default_pricelist_id
                if pricelist and rec.product_id:
                    rec.final_price = pricelist._get_product_price(rec.product_id, 1.0)
                else:
                    rec.final_price = rec.list_price
            else:
                rec.final_price = rec.list_price

    def button_push_price(self):
        errors = []
        platform = self.channel_id.platform
        for rec in self:
            try:
                method = getattr(rec, f'_push_price_to_{platform}', None)
                if callable(method):
                    method()
                else:
                    raise ValidationError(_('Platform "%s" chưa được hỗ trợ đẩy giá.') % platform)
            except Exception as e:
                errors.append(_('[%s] %s') % (rec.name, str(e)))
        if errors:
            raise ValidationError('\n\n'.join(errors))
        product_names = ', '.join(self.mapped('name'))
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Đẩy giá thành công'),
                'message': _('Đã đẩy giá lên %s thành công cho: %s') % (platform or '', product_names),
                'type': 'success',
                'sticky': False,
            }
        }

    def _auto_send_activity_to_admin(self):
        Activity = self.env['mail.activity'].sudo()
        model_id = self.env['ir.model']._get('product.product').id
        activity_type_id = self.env.ref('mail.mail_activity_data_todo').id
        admin_user_id = self.env.ref("base.user_admin").id
        channel_field_map = {
            'TikTok': 'tiktok_update_inventory_count',
            'Lazada': 'lazada_update_inventory_count',
            'Shopee': 'shopee_error_count',
        }
        # filter ngay từ đầu
        mappings = self.search([
            ('is_send_activity', '=', False),
            ('channel_id.name', 'in', list(channel_field_map.keys()))
        ])

        activities_vals = []

        for rec in mappings:
            field_name = channel_field_map.get(rec.channel_id.name)
            if not field_name:
                continue

            if field_name not in rec._fields:
                continue
            count = rec[field_name] or 0
            if count < 3:
                continue

            product = rec.product_id

            activities_vals.append({
                'activity_type_id': activity_type_id,
                'summary': f'{rec.channel_id.name} Inventory Sync Failed',
                'note': (
                    f'Product {product.name} - barcode: {product.barcode} '
                    f'has failed to sync inventory to {rec.channel_id.name} '
                    f'{count} times. Please check and resolve the issue.'
                ),
                'res_model_id': model_id,
                'res_id': product.id,
                'user_id': admin_user_id,
            })

            rec.is_send_activity = True

        if activities_vals:
            Activity.create(activities_vals)

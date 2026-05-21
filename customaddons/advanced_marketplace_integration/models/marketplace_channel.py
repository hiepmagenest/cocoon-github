from odoo import fields, models, api, _
from odoo.exceptions import UserError, ValidationError


class MarketplaceChannel(models.Model):
    _name = 'marketplace.channel'
    _description = 'Marketplace Channel'

    name = fields.Char(string='Channel Name', required=True)
    platform = fields.Selection([
        ('shopee', 'Shopee'),
        ('lazada', 'Lazada'),
        ('tiktok', 'TikTok'),
        ('amazon', 'Amazon'),
        ('shopify', 'Shopify'),
    ], string='Platform', required=True)
    default_pricelist_id = fields.Many2one('product.pricelist', string='Default Pricelist',
                                           help='Pricelist mặc định áp dụng khi loại giá là "Theo Pricelist"')
    warehouse_id = fields.Many2one('stock.warehouse', string='Kho Fulfillment',
                                   help='Kho sẽ được tự động gán cho đơn hàng từ kênh này')
    product_mapping_ids = fields.One2many('marketplace.product.mapping', 'channel_id', string='Bảng Giá Sản Phẩm')
    active = fields.Boolean(string='Active', default=True)


    def button_push_all_prices(self):
        errors = []
        platform = self.platform
        mappings = self.env['marketplace.product.mapping'].search([('channel_id', 'in', self.ids)])
        for rec in mappings:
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
        # for rec in self:
        #     mappings = rec.product_mapping_ids.filtered(lambda m: m.final_price > 0)
        #     if not mappings:
        #         raise UserError(_('Không có sản phẩm nào được cấu hình giá.'))
        #     mappings.button_push_price()

    @api.constrains('name')
    def _check_channel_name(self):
        for rec in self:
            if self.search([('name', '=', rec.name), ('id', '!=', rec.id)]):
                raise UserError(_('Channel Name must be unique!'))
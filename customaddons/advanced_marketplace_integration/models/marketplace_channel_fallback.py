# -*- coding: utf-8 -*-
from odoo import fields, models


class MarketplaceChannelFallback(models.Model):
    _name = 'marketplace.channel.fallback'
    _description = 'Kho Dự Phòng Theo Thứ Tự Ưu Tiên'
    _order = 'sequence, id'

    channel_id = fields.Many2one('marketplace.channel', string='Kênh', required=True, ondelete='cascade')
    warehouse_id = fields.Many2one('stock.warehouse', string='Kho Dự Phòng', required=True)
    sequence = fields.Integer(string='Thứ Tự Ưu Tiên', default=10)
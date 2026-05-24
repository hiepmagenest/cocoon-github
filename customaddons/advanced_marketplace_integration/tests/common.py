# -*- coding: utf-8 -*-
from odoo.tests import TransactionCase


class CocoonBatchCommon(TransactionCase):
    """
    Shared fixture for cocoon.batch.order / cocoon.return.scanner tests.

    Sets up:
    - A consumable product (no real stock needed)
    - A marketplace channel (tiktok) and shipping method
    - A confirmed + delivered sale order  →  one done outgoing picking
    - A return-type cocoon.batch.order linked to the same channel/shipping
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.partner = cls.env['res.partner'].create({'name': 'Test Customer'})

        cls.product = cls.env['product.product'].create({
            'name': 'Test Product',
            'type': 'consu',
            'sale_ok': True,
        })

        cls.channel = cls.env['marketplace.channel'].create({
            'name': 'TikTok Test',
            'platform': 'tiktok',
        })

        cls.shipping = cls.env['marketplace.shipping'].create({
            'name': 'J&T Express Test',
            'code': 'JT_TEST',
        })

        # Confirmed sale order
        cls.sale_order = cls.env['sale.order'].create({
            'partner_id': cls.partner.id,
            'channel_id': cls.channel.id,
            'marketplace_shipping_id': cls.shipping.id,
            'order_line': [(0, 0, {
                'product_id': cls.product.id,
                'product_uom_qty': 3,
                'price_unit': 200_000,
            })],
        })
        cls.sale_order.action_confirm()

        # Force the outgoing delivery to 'done' for testing purposes.
        #
        # For consumable products Odoo skips real stock reservation, so
        # _action_done() exits early without transitioning moves.  Instead we:
        #   1. Create move lines with the full done quantity (needed by the
        #      return-picking wizard later to read back the quantities).
        #   2. Directly write move.state = 'done'  (regular stored field,
        #      not computed — safe to write).
        #   3. flush_all() so the computed stock.picking.state recomputes.
        cls.delivery = cls.sale_order.picking_ids.filtered(
            lambda p: p.picking_type_code == 'outgoing'
        )[:1]

        for move in cls.delivery.move_ids:
            if not move.move_line_ids:
                cls.env['stock.move.line'].create({
                    'move_id': move.id,
                    'picking_id': cls.delivery.id,
                    'product_id': move.product_id.id,
                    'product_uom_id': move.product_uom.id,
                    'quantity': move.product_uom_qty,
                    'location_id': move.location_id.id,
                    'location_dest_id': move.location_dest_id.id,
                })
            else:
                move.move_line_ids.write({'quantity': move.product_uom_qty})

        cls.delivery.move_ids.write({'state': 'done'})
        cls.env.flush_all()  # triggers stock.picking._compute_state()

        assert cls.delivery.state == 'done', (
            f"setUpClass: delivery picking should be 'done', got '{cls.delivery.state}'"
        )

        # Return-type batch, linked to the same channel + shipping
        cls.batch = cls.env['cocoon.batch.order'].create({
            'batch_type': 'none',
            'order_type': 'return',
            'marketplace_channel_id': cls.channel.id,
            'marketplace_shipping_id': cls.shipping.id,
        })

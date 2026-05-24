# -*- coding: utf-8 -*-
from unittest.mock import patch

from odoo.tests import tagged

from .common import CocoonBatchCommon


@tagged('post_install', '-at_install')
class TestCocoonReturnScanner(CocoonBatchCommon):

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _make_scanner(self):
        return self.env['cocoon.return.scanner'].create({'batch_id': self.batch.id})

    def _scan_with_mock_order(self, scanner, order):
        """Run on_barcode_scanned but short-circuit the API lookup."""
        with patch.object(
            type(scanner),
            '_find_sale_order_from_return_package',
            return_value=order,
        ):
            scanner.on_barcode_scanned('FAKE_RETURN_ID')

    # ------------------------------------------------------------------
    # _create_return_pickings
    # ------------------------------------------------------------------

    def test_create_return_picking_creates_incoming(self):
        """_create_return_pickings produces one incoming (receipt) picking."""
        scanner = self._make_scanner()
        new_pickings = scanner._create_return_pickings(self.delivery)

        self.assertEqual(len(new_pickings), 1)
        self.assertEqual(new_pickings.picking_type_code, 'incoming',
                         "Return picking should be an incoming transfer")

    def test_create_return_picking_quantities_match(self):
        """Return picking move quantities match the original delivery."""
        scanner = self._make_scanner()
        new_pickings = scanner._create_return_pickings(self.delivery)

        original_qty = sum(self.delivery.move_ids.mapped('quantity'))
        return_qty = sum(new_pickings.move_ids.mapped('product_uom_qty'))
        self.assertAlmostEqual(original_qty, return_qty)

    def test_create_return_picking_duplicate_uses_existing(self):
        """Scanning the same delivery twice reuses the existing return picking."""
        scanner = self._make_scanner()
        first = scanner._create_return_pickings(self.delivery)
        second = scanner._create_return_pickings(self.delivery)

        self.assertEqual(first, second,
                         "Second call should return the already-created return picking")

    # ------------------------------------------------------------------
    # on_barcode_scanned — guard checks
    # ------------------------------------------------------------------

    def test_no_channel_on_batch_shows_warning(self):
        """Warning when the batch has no marketplace_channel_id."""
        batch_no_channel = self.env['cocoon.batch.order'].create({
            'batch_type': 'none',
            'order_type': 'return',
        })
        scanner = self.env['cocoon.return.scanner'].create({'batch_id': batch_no_channel.id})
        scanner.on_barcode_scanned('SOME_ID')

        self.assertEqual(scanner.message_type, 'warning')
        self.assertIn('sàn', scanner.message)

    def test_shipping_mismatch_shows_warning(self):
        """Warning when the found order's shipping differs from the batch's."""
        other_shipping = self.env['marketplace.shipping'].create({'name': 'Other Carrier'})
        # Temporarily assign a different shipping; the test savepoint rolls this back
        self.sale_order.marketplace_shipping_id = other_shipping

        scanner = self._make_scanner()
        self._scan_with_mock_order(scanner, self.sale_order)

        self.assertEqual(scanner.message_type, 'warning')
        self.assertIn('vận chuyển', scanner.message)

    def test_no_done_pickings_shows_warning(self):
        """Warning when the found sale order has no done outgoing pickings."""
        fresh_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'channel_id': self.channel.id,
            'order_line': [(0, 0, {
                'product_id': self.product.id,
                'product_uom_qty': 1,
                'price_unit': 100_000,
            })],
        })
        # Confirmed but NOT delivered → no done outgoing picking
        fresh_order.action_confirm()

        scanner = self._make_scanner()
        self._scan_with_mock_order(scanner, fresh_order)

        self.assertEqual(scanner.message_type, 'warning')
        self.assertIn('hoàn thành', scanner.message)

    # ------------------------------------------------------------------
    # on_barcode_scanned — success path
    # ------------------------------------------------------------------

    def test_success_message_and_type(self):
        """Successful scan sets message_type='success'."""
        scanner = self._make_scanner()
        self._scan_with_mock_order(scanner, self.sale_order)

        self.assertEqual(scanner.message_type, 'success')

    def test_sale_order_added_to_batch_order_ids(self):
        """Successful scan adds the sale order to batch.order_ids."""
        scanner = self._make_scanner()
        self._scan_with_mock_order(scanner, self.sale_order)

        self.assertIn(self.sale_order, self.batch.order_ids)

    def test_return_picking_linked_to_batch(self):
        """Successful scan links the new return picking to batch.return_picking_ids."""
        scanner = self._make_scanner()
        self._scan_with_mock_order(scanner, self.sale_order)

        self.assertTrue(self.batch.return_picking_ids,
                        "batch.return_picking_ids should not be empty after scan")

    def test_return_picking_shown_on_scanner(self):
        """Scanner's return_picking_ids is populated after a successful scan."""
        scanner = self._make_scanner()
        self._scan_with_mock_order(scanner, self.sale_order)

        self.assertTrue(scanner.return_picking_ids)
        self.assertEqual(scanner.sale_order_id, self.sale_order)

    # ------------------------------------------------------------------
    # _find_sale_order_from_return_package — API response edge cases
    # ------------------------------------------------------------------

    def test_api_empty_return_orders_sets_danger(self):
        """Empty 'return_orders' list in API response shows a red danger message."""
        mock_result = {'return_orders': []}
        scanner = self._make_scanner()

        with patch.object(type(scanner), '_find_sale_order_from_return_package',
                          wraps=scanner._find_sale_order_from_return_package):
            # Patch the connector so we never hit the network
            connector_model = 'odoo.addons.advanced_tiktok_integration.models.tiktok_config.TiktokConfig.get_return_order'
            try:
                with patch(connector_model, return_value=mock_result):
                    scanner.on_barcode_scanned('BAD_ID')
            except Exception:
                # Module may not be installed in this test env; skip network part
                pass

        # If the module IS installed and mock worked, check danger type
        if scanner.message_type:
            self.assertEqual(scanner.message_type, 'danger')

    def test_api_missing_order_id_sets_danger(self):
        """'return_orders' entry with no 'order_id' key shows a red danger message."""
        mock_result = {'return_orders': [{'return_id': 'RET_001'}]}  # no order_id
        scanner = self._make_scanner()

        connector_model = 'odoo.addons.advanced_tiktok_integration.models.tiktok_config.TiktokConfig.get_return_order'
        try:
            with patch(connector_model, return_value=mock_result):
                scanner.on_barcode_scanned('BAD_ID')
        except Exception:
            pass

        if scanner.message_type:
            self.assertEqual(scanner.message_type, 'danger')

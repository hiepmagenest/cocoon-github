/** @odoo-module **/

import BarcodePickingBatchModel from "@stock_barcode_picking_batch/models/barcode_picking_batch_model";
import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";

patch(BarcodePickingBatchModel.prototype, {

    // -------------------------------------------------------------------------
    // Getter: hiển thị prompt "Scan giỏ hàng" khi loại điều chuyển yêu cầu
    // và batch chưa được gán giỏ
    // -------------------------------------------------------------------------

    get barcodeInfo() {
        if (
            this.config.require_basket_scan &&
            !this.record.basket_id &&
            this.record.state === "in_progress"
        ) {
            return {
                class: "picking_basket_required",
                message: _t("Scan barcode giỏ hàng để bắt đầu"),
                icon: "shopping-basket",
                warning: false,
            };
        }
        return super.barcodeInfo;
    },

    // -------------------------------------------------------------------------
    // processBarcode: chặn scan sản phẩm nếu loại điều chuyển yêu cầu giỏ
    // nhưng batch chưa có giỏ
    // -------------------------------------------------------------------------

    async processBarcode(barcode) {
        const needBasket =
            this.config.require_basket_scan &&
            !this.record.basket_id &&
            this.record.state === "in_progress";

        if (needBasket) {
            // Thử gán giỏ từ barcode vừa scan
            const result = await this.orm.call(
                "stock.picking.batch",
                "barcode_scan_basket",
                [[this.resId], barcode]
            );
            if (result.success) {
                this.record.basket_id = result.basket_id;
                this.notification(
                    _t("✓ Đã gán giỏ: %s", result.basket_name),
                    { type: "success" }
                );
                this.trigger("update");
            } else {
                this.notification(result.warning, { type: "warning" });
            }
            return;
        }

        // Không bắt buộc giỏ (hoặc đã có giỏ) → xử lý barcode bình thường
        return super.processBarcode(barcode);
    },

    // -------------------------------------------------------------------------
    // createNewLine: chặn thêm sản phẩm không có trong batch
    // -------------------------------------------------------------------------

    async createNewLine(params) {
        const product = params?.fieldsParams?.product_id;
        if (product) {
            const productInBatch = this.currentState.lines.some(
                (line) => line.product_id.id === product.id
            );
            if (!productInBatch) {
                const productName =
                    (product.code ? `[${product.code}] ` : "") + product.display_name;
                this.notification(
                    _t('Sản phẩm "%s" không có trong batch.', productName),
                    { type: "danger" }
                );
                this.trigger("playSound", "error");
                return false;
            }
        }
        return super.createNewLine(...arguments);
    },

    // -------------------------------------------------------------------------
    // _shouldCreateLineOnExceed: tắt tạo overflow line (path 1)
    // -------------------------------------------------------------------------

    _shouldCreateLineOnExceed(_line) {
        return false;
    },

    // -------------------------------------------------------------------------
    // _updateLineQty: chặn cộng qty vượt nhu cầu (path 2)
    // -------------------------------------------------------------------------

    _updateLineQty(line, args) {
        if (args.qty_done && line.reserved_uom_qty) {
            const newQty = line.qty_done + args.qty_done;
            if (newQty > line.reserved_uom_qty) {
                this.notification(
                    _t(
                        'Sản phẩm "%s" đã đủ số lượng yêu cầu (%s/%s).',
                        line.product_id.display_name,
                        line.qty_done,
                        line.reserved_uom_qty
                    ),
                    { type: "danger" }
                );
                this.trigger("playSound", "error");
                return;
            }
        }
        return super._updateLineQty(line, args);
    },

    // -------------------------------------------------------------------------
    // save: sau mỗi lần ghi move lines → đồng bộ basket lines (nếu có giỏ)
    // -------------------------------------------------------------------------

    async save() {
        const result = await super.save(...arguments);
        if (this.record.basket_id) {
            try {
                await this.orm.call(
                    "stock.picking.batch",
                    "barcode_sync_basket_lines",
                    [[this.resId]]
                );
            } catch {
                // sync lỗi không block flow chính
            }
        }
        return result;
    },
});

/** @odoo-module **/

import BarcodePickingBatchModel from "@stock_barcode_picking_batch/models/barcode_picking_batch_model";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";
import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";

patch(BarcodePickingBatchModel.prototype, {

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

    async processBarcode(barcode) {
        const needBasket =
            this.config.require_basket_scan &&
            !this.record.basket_id &&
            this.record.state === "in_progress";

        if (needBasket) {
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

        return super.processBarcode(barcode);
    },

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
        // Block thêm line nếu picking đó đã được xác nhận
        const pickingId = params?.fieldsParams?.picking_id?.id;
        if (pickingId && this._isPickingValidated(pickingId)) {
            this.notification(
                _t("Picking này đã được xác nhận, không thể thêm sản phẩm."),
                { type: "warning" }
            );
            return false;
        }
        return super.createNewLine(...arguments);
    },

    _shouldCreateLineOnExceed(_line) {
        return false;
    },

    _updateLineQty(line, args) {
        const pickingId = line.picking_id && line.picking_id.id;

        if (pickingId && this._isPickingValidated(pickingId)) {
            this.notification(
                _t("Picking này đã được xác nhận, không thể sửa số lượng."),
                { type: "warning" }
            );
            return;
        }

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

        const wasAlreadyDone = pickingId && this._isPickingDone(pickingId);

        super._updateLineQty(line, args);

        if (pickingId && !wasAlreadyDone && this._isPickingDone(pickingId)) {
            if (!this._labelDialogShownPickings) {
                this._labelDialogShownPickings = new Set();
            }
            if (!this._labelDialogShownPickings.has(pickingId)) {
                this._labelDialogShownPickings.add(pickingId);
                this._showShippingLabelDialog(pickingId);
            }
        }
    },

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

    _isPickingDone(pickingId) {
        const lines = this.currentState.lines.filter(
            l => l.picking_id && l.picking_id.id === pickingId
        );
        if (!lines.length) return false;
        return lines.every(l => l.reserved_uom_qty > 0 && l.qty_done >= l.reserved_uom_qty);
    },

    // Gộp tất cả lines theo child picking thay vì theo location.
    get groupedLinesByLocation() {
        const allLines = [...this.groupedLines, ...this.packageLines];
        const groups = [];
        const groupMap = {};

        for (const line of allLines) {
            const picking = line.picking_id;
            const key = picking ? picking.id : 0;
            if (!groupMap[key]) {
                groupMap[key] = {
                    // Fake location object để template gốc không bị lỗi
                    location: picking
                        ? { id: picking.id, display_name: picking.name }
                        : { id: 0, display_name: "" },
                    picking,
                    lines: [],
                };
                groups.push(groupMap[key]);
            }
            groupMap[key].lines.push(line);
        }

        groups.sort((a, b) => {
            const na = (a.picking && a.picking.name) || "";
            const nb = (b.picking && b.picking.name) || "";
            return na < nb ? -1 : na > nb ? 1 : 0;
        });

        return groups;
    },

    // True nếu picking đã được validate (done) — qua DB state hoặc trong session hiện tại.
    _isPickingValidated(pickingId) {
        if (this._validatedPickings && this._validatedPickings.has(pickingId)) return true;
        const picking = this.cache.getRecord("stock.picking", pickingId);
        return picking && picking.state === "done";
    },

    // Returns pickings that are validated (done) — used by the template to show reprint buttons.
    get validatedPickings() {
        return this.record.picking_ids
            .map(id => this.cache.getRecord("stock.picking", id))
            .filter(p => p && p.sale_id && this._isPickingValidated(p.id))
            .map(p => ({ id: p.id, name: p.name, saleId: p.sale_id }));
    },

    async _showShippingLabelDialog(pickingId) {
        const picking = this.cache.getRecord("stock.picking", pickingId);
        const saleId = picking && picking.sale_id;
        if (!saleId) return;

        return new Promise(resolve => {
            this.dialogService.add(ConfirmationDialog, {
                title: _t("In nhãn vận chuyển"),
                body: _t("Đã scan đủ sản phẩm cho đơn này. Bạn có muốn xác nhận và in nhãn vận chuyển không?"),
                confirmLabel: _t("Xác nhận"),
                cancelLabel: _t("Bỏ qua"),
                confirm: async () => {
                    try {
                        await this.save();
                        await this.orm.call(
                            "stock.picking",
                            "button_validate",
                            [[pickingId]],
                            { context: { skip_backorder: true } }
                        );
                        if (!this._validatedPickings) {
                            this._validatedPickings = new Set();
                        }
                        this._validatedPickings.add(pickingId);
                        this.trigger("update");

                        const action = await this.orm.call(
                            "sale.order",
                            "action_print_shipping_label_single",
                            [[saleId]]
                        );
                        if (action && action.url) {
                            window.open(action.url, "_blank");
                        }
                    } catch {
                        this.notification(
                            _t("Lỗi khi xác nhận picking."),
                            { type: "danger" }
                        );
                    }
                    resolve();
                },
                cancel: () => resolve(),
            });
        });
    },
});

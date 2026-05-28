/** @odoo-module **/

import MainComponent from "@stock_barcode/components/main";
import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";

patch(MainComponent.prototype, {
    async reprintShippingLabel(saleId) {
        try {
            const action = await this.env.model.orm.call(
                "sale.order",
                "action_print_shipping_label_single",
                [[saleId]]
            );
            if (action && action.url) {
                window.open(action.url, "_blank");
            }
        } catch {
            this.env.model.notification(
                _t("Lỗi khi in lại nhãn vận chuyển."),
                { type: "danger" }
            );
        }
    },
});

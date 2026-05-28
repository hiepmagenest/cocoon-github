/** @odoo-module **/

import { MainMenu } from "@stock_barcode/main_menu/main_menu";
import { _t } from "@web/core/l10n/translation";
import { markup } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";

patch(MainMenu.prototype, {
    get barcodeHomeHelper() {
        const bullets = super.barcodeHomeHelper;
        const tags = {
            bold_s: markup`<b>`,
            bold_e: markup`</b>`,
        };
        bullets.push(_t("Scan a %(bold_s)spacking basket%(bold_e)s to open it", tags));
        return bullets;
    },
});

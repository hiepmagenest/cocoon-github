import { registry } from "@web/core/registry";
import { Component, useState } from "@odoo/owl";
import {
    BarcodeVideoScanner,
    isBarcodeScannerSupported,
} from "@web/core/barcode/barcode_video_scanner";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";

export class MobileBarcodeField extends Component {
    static template = "advanced_barcode.MobileBarcodeField";
    static components = { BarcodeVideoScanner };
    static props = { ...standardFieldProps };

    setup() {
        this.notification = useService("notification");
        this.supported = isBarcodeScannerSupported();
        this.isSmall = this.env.isSmall;
        this.state = useState({ error: null, lastBarcode: null });
    }

    async onResult(barcode) {
        if (!barcode) {
            return;
        }
        this.state.lastBarcode = barcode;
        await this.props.record.update({ [this.props.name]: barcode });
        if ("vibrate" in window.navigator) {
            window.navigator.vibrate(80);
        }
    }

    onError(error) {
        const message = (error && error.message) || _t("Camera error");
        this.state.error = message;
        this.notification.add(message, { type: "warning" });
    }
}

registry.category("fields").add("mobile_barcode_handler", {
    component: MobileBarcodeField,
    displayName: "Live Camera Barcode Scanner",
    supportedTypes: ["char"],
});
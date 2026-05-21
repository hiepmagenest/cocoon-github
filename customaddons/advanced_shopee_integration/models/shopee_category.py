from odoo import fields, models, api


class ShopeeCategory(models.Model):
    _name = 'shopee.category'
    _description = 'Shopee Category'
    _parent_name = 'shopee_parent_id'
    _inherit = ['marketplace.category']

    shopee_parent_id = fields.Many2one(
        comodel_name='shopee.category',
        string='Shopee Parent Category',
        ondelete='cascade',
    )

    @api.depends('name', 'shopee_parent_id.complete_name')
    def _compute_complete_name(self):
        for category in self:
            if category.shopee_parent_id:
                category.complete_name = f"{category.shopee_parent_id.complete_name} / {category.name}"
            else:
                category.complete_name = category.name

    def sync_category_from_marketplace(self, category_data):
        """
        Sync categories from Shopee API into shopee.category records.
        """
        channel = self.env.ref('advanced_marketplace_integration.channel_shopee')

        if not category_data:
            return False

        category_list = category_data.get('category_list', [])
        if not category_list:
            return False

        # Build a map: external_id (str) -> category data
        external_id_map = {str(cat['category_id']): cat for cat in category_list}

        # Build a map: external_id -> existing odoo record
        existing = self.search([
            ('external_id', 'in', list(external_id_map.keys())),
            ('channel_id', '=', channel.id),
        ])
        existing_map = {rec.external_id: rec for rec in existing}

        # First pass: create/update all records without parent_id
        create_data = []
        create_external_ids = []
        for cat in category_list:
            external_id = str(cat.get('category_id'))
            vals = {
                'name': cat.get('display_category_name', ''),
                'full_name': cat.get('original_category_name', ''),
                'is_leaf': not cat.get('has_children', True),
                'channel_id': channel.id,
                'external_id': external_id,
            }
            if external_id in existing_map:
                existing_map[external_id].write(vals)
            else:
                create_data.append(vals)
                create_external_ids.append(external_id)

        if create_data:
            new_recs = self.create(create_data)
            for external_id, rec in zip(create_external_ids, new_recs):
                existing_map[external_id] = rec

        # Second pass: update parent_id relationships
        for cat in category_list:
            external_id = str(cat.get('category_id'))
            parent_external_id = str(cat.get('parent_category_id', 0))
            record = existing_map.get(external_id)
            if not record:
                continue
            if parent_external_id and parent_external_id != '0':
                parent_record = existing_map.get(parent_external_id)
                if parent_record and record.shopee_parent_id.id != parent_record.id:
                    record.write({'shopee_parent_id': parent_record.id})
            elif record.shopee_parent_id:
                record.write({'shopee_parent_id': False})

        return True
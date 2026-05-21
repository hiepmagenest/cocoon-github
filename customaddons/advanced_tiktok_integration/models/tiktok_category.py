from odoo import fields, models, api


class TiktokCategory(models.Model):
    _name = "tiktok.category"
    _description = "Tiktok Category"
    _parent_name = 'tiktok_parent_id'
    _inherit = ['marketplace.category']

    tiktok_parent_id = fields.Many2one(
        comodel_name='tiktok.category',
        string='Tiktok Parent Category',
        ondelete='cascade',
    )

    @api.depends('name', 'tiktok_parent_id.complete_name')
    def _compute_complete_name(self):
        for category in self:
            if category.tiktok_parent_id:
                category.complete_name = f"{category.tiktok_parent_id.complete_name} / {category.name}"
            else:
                category.complete_name = category.name

    def sync_category_from_marketplace(self, category_data):
        """
        This method is used to sync category from marketplace to tiktok category.
        It will be called from marketplace category when the channel is tiktok.
        """
        tiktok_config = self.env.ref('advanced_tiktok_integration.tiktok_config_data').sudo()
        tiktok_category = self.env['tiktok.category'].sudo()
        channel = self.env.ref('advanced_marketplace_integration.channel_tiktok')
        if not category_data:
            return False

        categories = category_data.get('categories', [])
        if not categories:
            return False

        # Build a map: tiktok_id -> category data for parent resolution
        tiktok_id_map = {cat['id']: cat for cat in categories}

        # Build a map: tiktok_id -> existing odoo record
        existing = tiktok_category.search([
            ('external_id', 'in', list(tiktok_id_map.keys())),
            ('channel_id', '=', channel.id),
        ])
        existing_map = {rec.external_id: rec for rec in existing}

        # First pass: create/update all records without parent_id
        create_data = []
        create_tiktok_ids = []
        for cat in categories:
            tiktok_id = cat.get('id')
            vals = {
                'name': cat.get('local_name', ''),
                'is_leaf': cat.get('is_leaf', False),
                'channel_id': channel.id,
                'external_id': tiktok_id,
            }
            if tiktok_id in existing_map:
                existing_map[tiktok_id].write(vals)
            else:
                create_data.append(vals)
                create_tiktok_ids.append(tiktok_id)

        if create_data:
            new_recs = tiktok_category.create(create_data)
            for tiktok_id, rec in zip(create_tiktok_ids, new_recs):
                existing_map[tiktok_id] = rec

        # Second pass: update parent_id relationships
        for cat in categories:
            tiktok_id = cat.get('id')
            parent_tiktok_id = cat.get('parent_id', '0')
            record = existing_map.get(tiktok_id)
            if not record:
                continue
            if parent_tiktok_id and parent_tiktok_id != '0':
                parent_record = existing_map.get(parent_tiktok_id)
                if parent_record and record.tiktok_parent_id.id != parent_record.id:
                    record.write({'tiktok_parent_id': parent_record.id})
            elif record.tiktok_parent_id:
                record.write({'tiktok_parent_id': False})

        return True
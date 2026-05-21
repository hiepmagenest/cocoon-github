from odoo import fields, models, api


class MarketplaceCategory(models.Model):
    _name = 'marketplace.category'
    _description = 'Marketplace Category'
    _parent_name = 'parent_id'
    _rec_name = 'complete_name'
    _order = 'complete_name'

    name = fields.Char(
        string='Category Name',
        required=True
    )
    parent_id = fields.Many2one(
        comodel_name='marketplace.category',
        string='Parent Category',
        ondelete='cascade',
        index=True,
    )
    full_name = fields.Char(
        string='Full Name'
    )
    complete_name = fields.Char(
        string='Complete Name',
        compute='_compute_complete_name',
        store=True,
        recursive=True
    )
    channel_id = fields.Many2one(
        comodel_name='marketplace.channel',
        string='Channel',
        required=True,
        ondelete='cascade'
    )
    external_id = fields.Char(
        string='External Category ID',
        index=True
    )
    is_leaf = fields.Boolean(
        string='Is Leaf'
    )

    @api.depends('name', 'parent_id.complete_name')
    def _compute_complete_name(self):
        for category in self:
            if category.parent_id:
                category.complete_name = f'{category.parent_id.complete_name} / {category.name}'
            else:
                category.complete_name = category.name

    def sync_category_from_marketplace(self):
        pass
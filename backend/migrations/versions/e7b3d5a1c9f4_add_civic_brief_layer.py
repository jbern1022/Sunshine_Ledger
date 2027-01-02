"""add civic_brief layer and per-entry approval

Revision ID: e7b3d5a1c9f4
Revises: d4a9c2e7b1f3
Create Date: 2026-12-30

Backward compatible: the layer check only widens, and item_index is nullable.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'e7b3d5a1c9f4'
down_revision: Union[str, None] = 'd4a9c2e7b1f3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OLD_PAIRS = (
    "(layer = 'bill_says' AND origin = 'bill_text') OR "
    "(layer = 'expected_effect' AND origin = 'legislative_staff') OR "
    "(layer = 'expected_effect' AND origin = 'sunshine_ledger_ai') OR "
    "(layer = 'interpretation' AND origin = 'legislative_staff') OR "
    "(layer = 'interpretation' AND origin = 'sunshine_ledger_ai') OR "
    "(layer = 'who_it_affects' AND origin = 'sunshine_ledger_ai')"
)
_NEW_PAIRS = _OLD_PAIRS + " OR (layer = 'civic_brief' AND origin = 'sunshine_ledger_editorial')"


def _approval_index(*columns) -> None:
    op.drop_index('uq_bill_layer_reviews_one_approval', table_name='bill_layer_reviews')
    op.create_index(
        'uq_bill_layer_reviews_one_approval', 'bill_layer_reviews', list(columns), unique=True,
        postgresql_where=sa.text("decision = 'approved'"),
    )


def upgrade() -> None:
    op.drop_constraint('ck_bill_layers_allowed_pair', 'bill_layers', type_='check')
    op.create_check_constraint('ck_bill_layers_allowed_pair', 'bill_layers', _NEW_PAIRS)
    op.add_column('bill_layer_reviews', sa.Column('item_index', sa.Integer(), nullable=True))
    _approval_index('bill_layer_id', sa.text('coalesce(item_index, -1)'))


def downgrade() -> None:
    op.execute("DELETE FROM bill_layers WHERE layer = 'civic_brief'")
    _approval_index('bill_layer_id')
    op.drop_column('bill_layer_reviews', 'item_index')
    op.drop_constraint('ck_bill_layers_allowed_pair', 'bill_layers', type_='check')
    op.create_check_constraint('ck_bill_layers_allowed_pair', 'bill_layers', _OLD_PAIRS)

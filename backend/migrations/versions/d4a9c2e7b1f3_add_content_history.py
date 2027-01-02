"""keep earlier claim and bill text

Revision ID: d4a9c2e7b1f3
Revises: c8e3a1d7f5b2
Create Date: 2026-12-30

"""
from typing import Sequence, Union

from alembic import op

from app.models.history import TRIGGERS, BillTextHistory, ClaimHistory

revision: str = 'd4a9c2e7b1f3'
down_revision: Union[str, None] = 'c8e3a1d7f5b2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    ClaimHistory.__table__.create(op.get_bind())
    BillTextHistory.__table__.create(op.get_bind())
    op.execute(TRIGGERS)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS claims_keep_history ON claims")
    op.execute("DROP TRIGGER IF EXISTS bills_keep_text_history ON bills")
    op.execute("DROP FUNCTION IF EXISTS keep_claim_history(), keep_bill_text_history()")
    op.drop_table("bill_text_history")
    op.drop_table("claim_history")

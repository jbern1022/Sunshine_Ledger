"""sources: content hash and last-seen time, so unchanged sources are reused

Revision ID: f4b8c2e6a9d1
Revises: e7b3d5a1c9f4
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f4b8c2e6a9d1"
down_revision: Union[str, None] = "e7b3d5a1c9f4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Additive and nullable: existing rows are left as they are, and the previous code still runs.
    op.add_column("sources", sa.Column("content_hash", sa.String(64), nullable=True))
    op.add_column("sources", sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_sources_content_hash", "sources", ["content_hash"])


def downgrade() -> None:
    op.drop_index("ix_sources_content_hash", table_name="sources")
    op.drop_column("sources", "last_seen_at")
    op.drop_column("sources", "content_hash")

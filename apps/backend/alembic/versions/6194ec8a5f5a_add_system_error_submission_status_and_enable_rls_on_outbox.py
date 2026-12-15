"""add system_error submission status and enable RLS on submission_outbox

Revision ID: 6194ec8a5f5a
Revises: 74ec1d4fa206
Create Date: 2026-12-15 11:00:57.218002

"""
from alembic import op
from typing import Sequence, Union

# revision identifiers, used by Alembic.
revision: str = '6194ec8a5f5a'
down_revision: Union[str, Sequence[str], None] = '74ec1d4fa206'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "ALTER TYPE submission_status_enum "
        "ADD VALUE IF NOT EXISTS 'system_error'"
    )
    op.execute("ALTER TABLE submission_outbox ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    """Disable outbox RLS; PostgreSQL enum labels are retained."""
    op.execute("ALTER TABLE submission_outbox DISABLE ROW LEVEL SECURITY")

"""Personal Finance: actions (a money-move checklist; each row belongs to one user)

Revision ID: 025_personal_actions
Revises: 024_tv_devices
Create Date: 2026-11-30
"""
from alembic import op

revision = "025_personal_actions"
down_revision = "024_tv_devices"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS tbl_personal_action (
            id SERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL,
            action VARCHAR NOT NULL,
            from_account VARCHAR,
            to_account VARCHAR,
            amount NUMERIC(14, 2) NOT NULL DEFAULT 0,
            balance NUMERIC(14, 2),
            is_done BOOLEAN NOT NULL DEFAULT FALSE,
            done_on DATE
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_tbl_personal_action_user_id ON tbl_personal_action (user_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS tbl_personal_action")

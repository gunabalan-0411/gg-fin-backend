"""Personal Finance: one free-text note beside the Actions checklist (one row per user)

Revision ID: 026_personal_action_note
Revises: 025_personal_actions
Create Date: 2026-11-30
"""
from alembic import op

revision = "026_personal_action_note"
down_revision = "025_personal_actions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS tbl_personal_action_note (
            id SERIAL PRIMARY KEY,
            user_id INTEGER NOT NULL,
            text VARCHAR NOT NULL DEFAULT ''
        )
    """)
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS ix_tbl_personal_action_note_user_id ON tbl_personal_action_note (user_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS tbl_personal_action_note")

"""complaints: approved status, approved_at, approved_hash

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-02
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

PROOF = "status != 'approved' OR (approved_at IS NOT NULL AND approved_hash IS NOT NULL)"

# Migration 0001 passed an already-prefixed name, and the naming convention prefixed it again, so
# the live constraint is called this. op.f() marks a name as final so it is not expanded again.
OLD_STATUS_CHECK = "ck_complaints_ck_complaints_status_valid"


def upgrade() -> None:
    # Batch mode so the same migration also runs on SQLite (used by the tests).
    with op.batch_alter_table("complaints") as batch:
        batch.add_column(sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("approved_hash", sa.String(64), nullable=True))
        batch.drop_constraint(op.f(OLD_STATUS_CHECK), type_="check")
        # Short names: the naming convention expands them to ck_complaints_<name>.
        batch.create_check_constraint("status_valid", "status IN ('draft', 'approved')")
        batch.create_check_constraint("approved_has_proof", PROOF)


def downgrade() -> None:
    # Approved complaints go back to drafts: the approval proof is dropped with its columns.
    op.execute("UPDATE complaints SET status = 'draft' WHERE status = 'approved'")
    with op.batch_alter_table("complaints") as batch:
        batch.drop_constraint(op.f("ck_complaints_approved_has_proof"), type_="check")
        batch.drop_constraint(op.f("ck_complaints_status_valid"), type_="check")
        # Put back the name 0001 produced, so downgrade restores the exact earlier schema.
        batch.create_check_constraint(op.f(OLD_STATUS_CHECK), "status IN ('draft')")
        batch.drop_column("approved_hash")
        batch.drop_column("approved_at")

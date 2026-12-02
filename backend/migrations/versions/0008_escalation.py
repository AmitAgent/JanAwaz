"""escalations; submissions gain level and escalation_id

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-02
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
LIVE = "status IN ('pending', 'sent')"
LEVEL_MATCH = "(level = 1 AND escalation_id IS NULL) OR (level > 1 AND escalation_id IS NOT NULL)"


def upgrade() -> None:
    op.create_table(
        "escalations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("complaint_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("level", sa.Integer(), nullable=False),
        sa.Column("from_submission_id", sa.Uuid(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_hash", sa.String(64), nullable=True),
        sa.Column("approved_facts", JSON_TYPE, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["complaint_id"],
            ["complaints.id"],
            name=op.f("fk_escalations_complaint_id_complaints"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_escalations_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["from_submission_id"],
            ["submissions.id"],
            name=op.f("fk_escalations_from_submission_id_submissions"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_escalations")),
        sa.UniqueConstraint("complaint_id", "level", name=op.f("uq_escalations_complaint_level")),
        sa.CheckConstraint(
            "status IN ('draft', 'approved', 'submitted')",
            name=op.f("ck_escalations_status_valid"),
        ),
        sa.CheckConstraint("level >= 2 AND level <= 5", name=op.f("ck_escalations_level_valid")),
        sa.CheckConstraint(
            "status = 'draft' OR (approved_at IS NOT NULL AND approved_hash IS NOT NULL "
            "AND approved_facts IS NOT NULL)",
            name=op.f("ck_escalations_nondraft_has_proof"),
        ),
    )
    op.create_index(op.f("ix_escalations_complaint_id"), "escalations", ["complaint_id"])
    op.create_index(op.f("ix_escalations_user_id"), "escalations", ["user_id"])

    # One live submission per complaint AND level (was: per complaint).
    op.drop_index("uq_submissions_one_live", table_name="submissions")
    with op.batch_alter_table("submissions") as batch:
        batch.add_column(
            sa.Column("level", sa.Integer(), nullable=False, server_default=sa.text("1"))
        )
        batch.add_column(sa.Column("escalation_id", sa.Uuid(), nullable=True))
        batch.create_foreign_key(
            op.f("fk_submissions_escalation_id_escalations"),
            "escalations",
            ["escalation_id"],
            ["id"],
            ondelete="RESTRICT",
        )
        batch.create_check_constraint("level_valid", "level >= 1")
        batch.create_check_constraint("escalation_matches_level", LEVEL_MATCH)
    op.create_index(
        "uq_submissions_one_live",
        "submissions",
        ["complaint_id", "level"],
        unique=True,
        postgresql_where=sa.text(LIVE),
        sqlite_where=sa.text(LIVE),
    )


def downgrade() -> None:
    # Destructive for escalations: an escalation submission cannot exist without the new columns,
    # so escalations and the submissions (and their events) made from them are deleted.
    op.drop_index("uq_submissions_one_live", table_name="submissions")
    with op.batch_alter_table("submissions") as batch:
        batch.drop_constraint(op.f("ck_submissions_escalation_matches_level"), type_="check")
        batch.drop_constraint(op.f("ck_submissions_level_valid"), type_="check")
        batch.drop_constraint(op.f("fk_submissions_escalation_id_escalations"), type_="foreignkey")
    op.execute("DELETE FROM escalations")
    op.execute(
        "DELETE FROM submission_events WHERE submission_id IN "
        "(SELECT id FROM submissions WHERE level > 1)"
    )
    op.execute("DELETE FROM submissions WHERE level > 1")
    with op.batch_alter_table("submissions") as batch:
        batch.drop_column("escalation_id")
        batch.drop_column("level")
    op.drop_table("escalations")
    op.create_index(
        "uq_submissions_one_live",
        "submissions",
        ["complaint_id"],
        unique=True,
        postgresql_where=sa.text(LIVE),
        sqlite_where=sa.text(LIVE),
    )

"""submissions, submission_events, complaints.status gains 'submitted'

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-02
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
NEW_PROOF = "status = 'draft' OR (approved_at IS NOT NULL AND approved_hash IS NOT NULL)"
OLD_PROOF = "status != 'approved' OR (approved_at IS NOT NULL AND approved_hash IS NOT NULL)"
LIVE = "status IN ('pending', 'sent')"


def upgrade() -> None:
    with op.batch_alter_table("complaints") as batch:
        batch.drop_constraint(op.f("ck_complaints_status_valid"), type_="check")
        batch.drop_constraint(op.f("ck_complaints_approved_has_proof"), type_="check")
        batch.create_check_constraint(
            "status_valid", "status IN ('draft', 'approved', 'submitted')"
        )
        batch.create_check_constraint("nondraft_has_proof", NEW_PROOF)

    op.create_table(
        "submissions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("complaint_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("reference", sa.String(32), nullable=False),
        sa.Column("approved_hash", sa.String(64), nullable=False),
        sa.Column("send_hash", sa.String(64), nullable=False),
        sa.Column("recipient_id", sa.String(64), nullable=False),
        sa.Column("recipient_name", sa.String(200), nullable=False),
        sa.Column("recipient_email", sa.String(320), nullable=False),
        sa.Column("recipient_source_url", sa.String(500), nullable=True),
        sa.Column("recipient_verified_on", sa.Date(), nullable=True),
        sa.Column("attachment_manifest", JSON_TYPE, nullable=False),
        sa.Column("provider", sa.String(32), nullable=True),
        sa.Column("provider_message_id", sa.String(255), nullable=True),
        sa.Column("error_code", sa.String(64), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["complaint_id"],
            ["complaints.id"],
            name=op.f("fk_submissions_complaint_id_complaints"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_submissions_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_submissions")),
        sa.UniqueConstraint("reference", name=op.f("uq_submissions_reference")),
        sa.UniqueConstraint(
            "complaint_id", "idempotency_key", name=op.f("uq_submissions_complaint_key")
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'sent', 'failed')", name=op.f("ck_submissions_status_valid")
        ),
        sa.CheckConstraint(
            "status != 'sent' OR sent_at IS NOT NULL", name=op.f("ck_submissions_sent_has_time")
        ),
    )
    op.create_index(op.f("ix_submissions_complaint_id"), "submissions", ["complaint_id"])
    op.create_index(op.f("ix_submissions_user_id"), "submissions", ["user_id"])
    op.create_index(
        "uq_submissions_one_live",
        "submissions",
        ["complaint_id"],
        unique=True,
        postgresql_where=sa.text(LIVE),
        sqlite_where=sa.text(LIVE),
    )

    op.create_table(
        "submission_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("submission_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("official_reference", sa.String(100), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("recorded_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["submission_id"],
            ["submissions.id"],
            name=op.f("fk_submission_events_submission_id_submissions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["recorded_by_user_id"],
            ["users.id"],
            name=op.f("fk_submission_events_recorded_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_submission_events")),
        sa.CheckConstraint(
            "kind IN ('delivered', 'bounced', 'official_acknowledged', 'official_reply')",
            name=op.f("ck_submission_events_kind_valid"),
        ),
        sa.CheckConstraint(
            "source IN ('provider', 'citizen_reported', 'reviewer')",
            name=op.f("ck_submission_events_source_valid"),
        ),
    )
    op.create_index(
        op.f("ix_submission_events_submission_id"), "submission_events", ["submission_id"]
    )


def downgrade() -> None:
    op.drop_table("submission_events")
    op.drop_table("submissions")
    # Submitted complaints go back to approved (they keep their approval proof).
    op.execute("UPDATE complaints SET status = 'approved' WHERE status = 'submitted'")
    with op.batch_alter_table("complaints") as batch:
        batch.drop_constraint(op.f("ck_complaints_nondraft_has_proof"), type_="check")
        batch.drop_constraint(op.f("ck_complaints_status_valid"), type_="check")
        batch.create_check_constraint("status_valid", "status IN ('draft', 'approved')")
        batch.create_check_constraint("approved_has_proof", OLD_PROOF)

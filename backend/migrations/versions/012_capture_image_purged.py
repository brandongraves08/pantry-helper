"""Capture image purge marker.

Retention keeps capture rows for auditability: it deletes the image file and
sets ``image_path = NULL`` plus ``image_purged_at``. ``image_path`` therefore
has to be nullable.

Revision ID: 012
Revises: 011
Create Date: 2026-12-17

"""
from alembic import op
import sqlalchemy as sa

revision = "012"
down_revision = "011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("captures") as batch_op:
        batch_op.alter_column(
            "image_path",
            existing_type=sa.String(),
            nullable=True,
        )
        batch_op.add_column(
            sa.Column("image_purged_at", sa.DateTime(timezone=True), nullable=True)
        )


def downgrade() -> None:
    bind = op.get_bind()
    purged = bind.execute(
        sa.text("SELECT count(*) FROM captures WHERE image_path IS NULL")
    ).scalar()
    if purged:
        raise RuntimeError(
            "cannot downgrade 012: "
            f"{purged} captures row(s) have image_path IS NULL (images already "
            "purged). Backfill image_path before downgrading."
        )

    with op.batch_alter_table("captures") as batch_op:
        batch_op.drop_column("image_purged_at")
        batch_op.alter_column(
            "image_path",
            existing_type=sa.String(),
            nullable=False,
        )

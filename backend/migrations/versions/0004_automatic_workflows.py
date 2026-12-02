"""Durable automatic workflows."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "dubbing_runs", sa.Column("speaker_voices", sa.JSON(), server_default="{}", nullable=False)
    )
    op.add_column("dubbing_segments", sa.Column("voice_override", sa.String(), nullable=True))
    op.create_table(
        "automatic_workflows",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.Column(
            "project_id",
            sa.String(),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column("config_fingerprint", sa.String(), nullable=False),
        sa.Column("stage", sa.String(), nullable=False),
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("message", sa.String(), nullable=False),
        sa.Column("transcription_id", sa.String(), sa.ForeignKey("jobs.id", ondelete="SET NULL")),
        sa.Column(
            "translation_id", sa.String(), sa.ForeignKey("translation_runs.id", ondelete="SET NULL")
        ),
        sa.Column("dubbing_id", sa.String(), sa.ForeignKey("dubbing_runs.id", ondelete="SET NULL")),
        sa.Column(
            "render_id", sa.String(), sa.ForeignKey("dubbing_renders.id", ondelete="SET NULL")
        ),
    )


def downgrade():
    op.drop_table("automatic_workflows")
    with op.batch_alter_table("dubbing_segments") as batch_op:
        batch_op.drop_column("voice_override")
    with op.batch_alter_table("dubbing_runs") as batch_op:
        batch_op.drop_column("speaker_voices")

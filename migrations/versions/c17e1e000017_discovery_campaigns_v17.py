"""EVIDENCE-X v0.17 discovery campaigns and run receipts."""
from alembic import op
import sqlalchemy as sa
revision = "c17e1e000017"
down_revision = "c15e1e000015"
branch_labels = None
depends_on = None
def upgrade():
    op.create_table("discovery_campaigns_v17",
        sa.Column("id",sa.String(80),primary_key=True),sa.Column("name",sa.String(200),nullable=False),
        sa.Column("provider",sa.String(32),nullable=False),sa.Column("query",sa.Text(),nullable=True),
        sa.Column("target_url",sa.Text(),nullable=True),sa.Column("jurisdiction",sa.String(24),nullable=False),
        sa.Column("interval_hours",sa.Integer(),nullable=False),sa.Column("enabled",sa.Boolean(),nullable=False),
        sa.Column("next_run_at",sa.DateTime(timezone=True),nullable=False),
        sa.Column("last_run_at",sa.DateTime(timezone=True),nullable=True),
        sa.Column("created_at",sa.DateTime(timezone=True),nullable=False))
    op.create_index("discovery_campaign_due_v17","discovery_campaigns_v17",["enabled","next_run_at"])
    op.create_table("discovery_runs_v17",
        sa.Column("id",sa.String(80),primary_key=True),
        sa.Column("campaign_id",sa.String(80),sa.ForeignKey("discovery_campaigns_v17.id"),nullable=False),
        sa.Column("status",sa.String(24),nullable=False),sa.Column("discovered_count",sa.Integer(),nullable=False),
        sa.Column("captured_count",sa.Integer(),nullable=False),sa.Column("skipped_count",sa.Integer(),nullable=False),
        sa.Column("errors_json",sa.Text(),nullable=False),sa.Column("summary_json",sa.Text(),nullable=False),
        sa.Column("started_at",sa.DateTime(timezone=True),nullable=False),
        sa.Column("completed_at",sa.DateTime(timezone=True),nullable=True))
    op.create_table("discovery_hits_v17",
        sa.Column("id",sa.String(80),primary_key=True),
        sa.Column("campaign_id",sa.String(80),sa.ForeignKey("discovery_campaigns_v17.id"),nullable=False),
        sa.Column("run_id",sa.String(80),sa.ForeignKey("discovery_runs_v17.id"),nullable=False),
        sa.Column("external_ref",sa.String(500),nullable=False),sa.Column("title",sa.String(500),nullable=False),
        sa.Column("canonical_url",sa.Text(),nullable=True),sa.Column("published_at",sa.String(80),nullable=True),
        sa.Column("source_id",sa.String(80),sa.ForeignKey("sources.id"),nullable=True),
        sa.Column("state",sa.String(40),nullable=False),sa.Column("created_at",sa.DateTime(timezone=True),nullable=False),
        sa.UniqueConstraint("campaign_id","external_ref",name="uq_discovery_hit_campaign_ref_v17"))
    op.create_index("discovery_hit_run_v17","discovery_hits_v17",["run_id"])
def downgrade():
    op.drop_index("discovery_hit_run_v17",table_name="discovery_hits_v17")
    op.drop_table("discovery_hits_v17");op.drop_table("discovery_runs_v17")
    op.drop_index("discovery_campaign_due_v17",table_name="discovery_campaigns_v17")
    op.drop_table("discovery_campaigns_v17")

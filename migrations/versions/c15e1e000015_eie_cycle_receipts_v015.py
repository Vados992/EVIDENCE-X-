"""Evidence Intelligence v0.15 immutable-as-recorded cycle receipts (locally tamper-detectable).

Revision ID: c15e1e000015
Revises: e13a6c291ac0
"""
from alembic import op
import sqlalchemy as sa

revision='c15e1e000015'
down_revision='e13a6c291ac0'
branch_labels=None
depends_on=None


def upgrade():
    op.create_table('eie_cycle_receipts_v15',
        sa.Column('id',sa.String(80),primary_key=True),
        sa.Column('subject_id',sa.String(80),sa.ForeignKey('entities.id'),nullable=False),
        sa.Column('scope_key',sa.String(150),nullable=False),
        sa.Column('hypothesis_id',sa.String(80),sa.ForeignKey('eie_hypotheses_v12.id'),nullable=False),
        sa.Column('report_json',sa.Text(),nullable=False),
        sa.Column('report_sha256',sa.String(64),nullable=False),
        sa.Column('actor',sa.String(100),nullable=False),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False))
    op.create_index('eie_cycle_subject_scope_v15','eie_cycle_receipts_v15',['subject_id','scope_key'])


def downgrade():
    op.drop_index('eie_cycle_subject_scope_v15',table_name='eie_cycle_receipts_v15')
    op.drop_table('eie_cycle_receipts_v15')

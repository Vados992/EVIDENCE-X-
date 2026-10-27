"""Evidence intelligence proposals, independent human reviews and documentary plans.

Revision ID: 91a3b7f0e12c
Revises: 51e06b97a61a
"""
from alembic import op
import sqlalchemy as sa

revision='91a3b7f0e12c'
down_revision='51e06b97a61a'
branch_labels=None
depends_on=None


def upgrade():
    op.create_table('eie_assertions_v12',
        sa.Column('id',sa.String(80),primary_key=True),
        sa.Column('subject_id',sa.String(80),sa.ForeignKey('entities.id'),nullable=False),
        sa.Column('predicate',sa.String(50),nullable=False),
        sa.Column('scope_key',sa.String(150),nullable=False),
        sa.Column('value_json',sa.Text(),nullable=False),
        sa.Column('country',sa.String(2)),
        sa.Column('valid_from',sa.String(10)),
        sa.Column('valid_to',sa.String(10)),
        sa.Column('source_id',sa.String(80),sa.ForeignKey('sources.id'),nullable=False),
        sa.Column('source_locator',sa.String(250),nullable=False),
        sa.Column('supporting_quote',sa.Text()),
        sa.Column('quote_verified',sa.Boolean(),nullable=False),
        sa.Column('review_state',sa.String(24),nullable=False),
        sa.Column('proposed_by',sa.String(100),nullable=False),
        sa.Column('reviewer',sa.String(100)),
        sa.Column('rationale',sa.Text()),
        sa.Column('created_at',sa.DateTime(timezone=True)),
        sa.UniqueConstraint('subject_id','predicate','scope_key','source_id','source_locator',
                            name='unique_eie_assertion_origin'))
    op.create_index('eie_v12_scope','eie_assertions_v12',['subject_id','scope_key'])
    op.create_table('eie_hypotheses_v12',
        sa.Column('id',sa.String(80),primary_key=True),
        sa.Column('kind',sa.String(40),nullable=False),
        sa.Column('subject_id',sa.String(80),sa.ForeignKey('entities.id'),nullable=False),
        sa.Column('target_id',sa.String(80),sa.ForeignKey('entities.id')),
        sa.Column('reference',sa.String(150),nullable=False),
        sa.Column('question',sa.String(2000),nullable=False),
        sa.Column('state',sa.String(40),nullable=False),
        sa.Column('proposed_by',sa.String(100),nullable=False),
        sa.Column('reviewer',sa.String(100)),
        sa.Column('reviewer_note',sa.Text()),
        sa.Column('created_at',sa.DateTime(timezone=True)))
    op.create_table('eie_hypothesis_evidence_v12',
        sa.Column('id',sa.String(80),primary_key=True),
        sa.Column('hypothesis_id',sa.String(80),sa.ForeignKey('eie_hypotheses_v12.id'),nullable=False),
        sa.Column('requirement',sa.String(70),nullable=False),
        sa.Column('source_id',sa.String(80),sa.ForeignKey('sources.id'),nullable=False),
        sa.Column('locator',sa.String(250),nullable=False),
        sa.Column('supporting_quote',sa.Text()),
        sa.Column('quote_verified',sa.Boolean(),nullable=False),
        sa.Column('review_state',sa.String(24),nullable=False),
        sa.Column('proposed_by',sa.String(100),nullable=False),
        sa.Column('reviewer',sa.String(100)),
        sa.Column('rationale',sa.Text()),
        sa.UniqueConstraint('hypothesis_id','requirement','source_id','locator',
                            name='unique_eie_hypothesis_support'))


def downgrade():
    op.drop_table('eie_hypothesis_evidence_v12')
    op.drop_table('eie_hypotheses_v12')
    op.drop_index('eie_v12_scope',table_name='eie_assertions_v12')
    op.drop_table('eie_assertions_v12')

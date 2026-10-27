"""Conservative multilingual source-anchored research proposals.

Revision ID: e13a6c291ac0
Revises: 91a3b7f0e12c
"""
from alembic import op
import sqlalchemy as sa
revision='e13a6c291ac0'
down_revision='91a3b7f0e12c'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('eie_candidates_v13',
        sa.Column('id',sa.String(80),primary_key=True),
        sa.Column('subject_id',sa.String(80),sa.ForeignKey('entities.id'),nullable=False),
        sa.Column('source_id',sa.String(80),sa.ForeignKey('sources.id'),nullable=False),
        sa.Column('predicate',sa.String(40),nullable=False),
        sa.Column('scope_key',sa.String(150),nullable=False),
        sa.Column('value_json',sa.Text(),nullable=False),
        sa.Column('quote',sa.Text(),nullable=False),
        sa.Column('locator',sa.String(180),nullable=False),
        sa.Column('language',sa.String(6),nullable=False),
        sa.Column('method',sa.String(30),nullable=False),
        sa.Column('proposal_hash',sa.String(64),nullable=False,unique=True),
        sa.Column('scope_anchored',sa.Boolean(),nullable=False),
        sa.Column('state',sa.String(30),nullable=False),
        sa.Column('assertion_id',sa.String(80),sa.ForeignKey('eie_assertions_v12.id')),
        sa.Column('reviewer',sa.String(100)),
        sa.Column('rationale',sa.Text()))
    op.create_index('eie_candidates_v13_lookup','eie_candidates_v13',
                    ['subject_id','scope_key','predicate'])

def downgrade():
    op.drop_index('eie_candidates_v13_lookup',table_name='eie_candidates_v13')
    op.drop_table('eie_candidates_v13')

"""Auditable participation, payment continuity and court-document identity records.

Revision ID: 51e06b97a61a
Revises: 354613f6218b
"""
from alembic import op
import sqlalchemy as sa

revision='51e06b97a61a'
down_revision='354613f6218b'
branch_labels=None
depends_on=None


def upgrade():
    op.create_table('funding_participations_v6',
        sa.Column('id',sa.String(80),primary_key=True),
        sa.Column('project_ref',sa.String(150),nullable=False),
        sa.Column('participant_name',sa.String(500),nullable=False),
        sa.Column('participant_country',sa.String(2)),
        sa.Column('participant_role',sa.String(60),nullable=False),
        sa.Column('identifiers_json',sa.Text(),nullable=False),
        sa.Column('source_id',sa.String(80),sa.ForeignKey('sources.id'),nullable=False),
        sa.Column('source_locator',sa.String(250),nullable=False),
        sa.Column('funding_kind',sa.String(32)),
        sa.Column('amount',sa.Numeric(20,2)),
        sa.Column('currency',sa.String(3)),
        sa.Column('canonical_entity_id',sa.String(80),sa.ForeignKey('entities.id')),
        sa.Column('match_state',sa.String(24),nullable=False),
        sa.Column('reviewer_note',sa.Text()),
        sa.Column('reviewer_actor',sa.String(100)),
        sa.Column('created_at',sa.Date(),nullable=False),
        sa.UniqueConstraint('source_id','project_ref','source_locator',name='unique_v6_source_participation'))
    op.create_index('funding_v6_project','funding_participations_v6',['project_ref'])
    op.create_table('payment_continuity_v6',
        sa.Column('id',sa.String(80),primary_key=True),
        sa.Column('incoming_record_id',sa.String(80),sa.ForeignKey('financial_records.id'),nullable=False),
        sa.Column('outgoing_record_id',sa.String(80),sa.ForeignKey('financial_records.id'),nullable=False),
        sa.Column('attestation_source_id',sa.String(80),sa.ForeignKey('sources.id'),nullable=False),
        sa.Column('attestation_locator',sa.String(250),nullable=False),
        sa.Column('shared_transaction_reference',sa.String(150),nullable=False),
        sa.Column('state',sa.String(32),nullable=False),
        sa.Column('reviewer_note',sa.Text()),
        sa.Column('reviewer_actor',sa.String(100)),
        sa.UniqueConstraint('incoming_record_id','outgoing_record_id',name='unique_v6_payment_pair'))
    op.create_table('court_documents_v6',
        sa.Column('id',sa.String(80),primary_key=True),
        sa.Column('celex',sa.String(30),nullable=False),
        sa.Column('language',sa.String(2),nullable=False),
        sa.Column('source_id',sa.String(80),sa.ForeignKey('sources.id'),nullable=False),
        sa.Column('retrieved_url',sa.Text(),nullable=False),
        sa.Column('format',sa.String(30),nullable=False),
        sa.Column('review_state',sa.String(30),nullable=False),
        sa.Column('reviewer_note',sa.Text()),
        sa.Column('reviewer_actor',sa.String(100)),
        sa.UniqueConstraint('source_id','celex','language',name='unique_v6_court_source'))


def downgrade():
    op.drop_table('court_documents_v6')
    op.drop_table('payment_continuity_v6')
    op.drop_index('funding_v6_project',table_name='funding_participations_v6')
    op.drop_table('funding_participations_v6')

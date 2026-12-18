"""anno fiscale di dichiarazione per mese di lavoro

Revision ID: d2b7c4e8a190
Revises: c6a1d9e3f725
Create Date: 2026-12-18 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'd2b7c4e8a190'
down_revision = 'c6a1d9e3f725'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'fiscal_periods',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('year', sa.Integer(), nullable=False),
        sa.Column('month', sa.Integer(), nullable=False),
        sa.Column('fiscal_year', sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_fiscal_periods')),
        sa.UniqueConstraint('year', 'month', name='uq_fiscal_periods_year_month'),
    )


def downgrade():
    op.drop_table('fiscal_periods')

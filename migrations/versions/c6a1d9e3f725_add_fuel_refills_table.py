"""tabella dei rifornimenti di carburante

Revision ID: c6a1d9e3f725
Revises: b4e8f2a6d913
Create Date: 2026-12-17 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c6a1d9e3f725'
down_revision = 'b4e8f2a6d913'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'fuel_refills',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('date', sa.Date(), nullable=False),
        sa.Column('odometer_km', sa.Integer(), nullable=False),
        sa.Column('amount', sa.Numeric(10, 2), nullable=False),
        sa.Column('price_per_liter', sa.Numeric(6, 3), nullable=True),
        sa.Column('full_tank', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_fuel_refills')),
    )
    with op.batch_alter_table('fuel_refills', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_fuel_refills_date'), ['date'], unique=False)


def downgrade():
    with op.batch_alter_table('fuel_refills', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_fuel_refills_date'))
    op.drop_table('fuel_refills')

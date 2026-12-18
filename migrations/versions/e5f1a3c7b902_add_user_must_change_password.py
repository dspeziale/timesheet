"""Aggiunge users.must_change_password (cambio password al primo accesso)

Revision ID: e5f1a3c7b902
Revises: d2b7c4e8a190
Create Date: 2026-12-18
"""
from alembic import op
import sqlalchemy as sa


revision = 'e5f1a3c7b902'
down_revision = 'd2b7c4e8a190'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('must_change_password', sa.Boolean(), nullable=False,
                                      server_default=sa.false()))


def downgrade():
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('must_change_password')

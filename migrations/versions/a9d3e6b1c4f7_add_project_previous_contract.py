"""collega ogni commessa al contratto che rinnova

Revision ID: a9d3e6b1c4f7
Revises: f1c4e82a7d63
Create Date: 2026-11-30 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'a9d3e6b1c4f7'
down_revision = 'f1c4e82a7d63'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('projects', schema=None) as batch_op:
        batch_op.add_column(sa.Column('previous_project_id', sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            batch_op.f('fk_projects_previous_project_id_projects'),
            'projects', ['previous_project_id'], ['id'], ondelete='SET NULL')


def downgrade():
    with op.batch_alter_table('projects', schema=None) as batch_op:
        batch_op.drop_constraint(
            batch_op.f('fk_projects_previous_project_id_projects'), type_='foreignkey')
        batch_op.drop_column('previous_project_id')

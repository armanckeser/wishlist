"""Add currency to wishlistitem

Revision ID: a7c9e1d3f5b8
Revises: d8f1a3c5e7b9
Create Date: 2026-12-26 00:00:00.000000

"""
import sqlalchemy as sa
import sqlmodel.sql.sqltypes
from alembic import op

# revision identifiers, used by Alembic.
revision = 'a7c9e1d3f5b8'
down_revision = 'd8f1a3c5e7b9'
branch_labels = None
depends_on = None


def upgrade():
    # Existing rows stay null, which shows as "$" like before.
    op.add_column(
        'wishlistitem',
        sa.Column('currency', sqlmodel.sql.sqltypes.AutoString(length=3), nullable=True),
    )


def downgrade():
    op.drop_column('wishlistitem', 'currency')

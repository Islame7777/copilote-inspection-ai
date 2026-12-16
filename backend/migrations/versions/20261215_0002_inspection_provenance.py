"""Track inspection provenance without removing historical data."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261215_0002"
down_revision = "20261215_0001"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    columns = {column["name"] for column in inspect(bind).get_columns("inspections")}
    if "provenance" not in columns:
        op.add_column(
            "inspections",
            sa.Column("provenance", sa.String(length=20), nullable=False,
                      server_default="non_verifiee"),
        )
    # Existing rows have unknown origin: retain them and mark them explicitly.
    op.execute("UPDATE inspections SET provenance = 'non_verifiee' WHERE provenance IS NULL")
    if bind.dialect.name == "postgresql":
        op.execute("""
        CREATE OR REPLACE VIEW bi_fact_inspections AS
        SELECT i.id AS inspection_id, i.created_at, i.status, i.conflict_flag,
               c.equipment_name, i.detections ->> 'detector' AS detector,
               COALESCE(NULLIF(i.detections -> 'results' ->> 'n_defauts','')::integer,
                        CASE WHEN i.detections ->> 'is_anomaly' = 'true' THEN 1 ELSE 0 END) AS defect_count,
               i.transcript IS NOT NULL AND i.transcript <> '' AS has_transcript,
               i.provenance
        FROM inspections i LEFT JOIN inspection_contexts c ON c.inspection_id = i.id
        """)


def downgrade():
    # Deliberately retain provenance and historical rows if an operator rolls back.
    pass

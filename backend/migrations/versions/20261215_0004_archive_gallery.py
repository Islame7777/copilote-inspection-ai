"""Add reversible inspection archive and exclude archived rows from BI views."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261215_0004"
down_revision = "20261215_0003"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    columns = {column["name"] for column in inspect(bind).get_columns("inspections")}
    if "archived_at" not in columns:
        op.add_column("inspections", sa.Column("archived_at", sa.DateTime(), nullable=True))
    if bind.dialect.name == "postgresql":
        op.execute("""
        CREATE OR REPLACE VIEW bi_fact_inspections AS
        SELECT i.id AS inspection_id, i.created_at, i.status, i.conflict_flag,
               c.equipment_name, i.detections ->> 'detector' AS detector,
               COALESCE(NULLIF(i.detections -> 'results' ->> 'n_defauts','')::integer,
                        CASE WHEN i.detections ->> 'is_anomaly' = 'true' THEN 1 ELSE 0 END) AS defect_count,
               i.transcript IS NOT NULL AND i.transcript <> '' AS has_transcript,
               i.provenance, i.archived_at
        FROM inspections i LEFT JOIN inspection_contexts c ON c.inspection_id = i.id
        WHERE i.archived_at IS NULL
        """)
        op.execute("""
        CREATE OR REPLACE VIEW bi_fact_detections AS
        SELECT i.id AS inspection_id, i.created_at, c.equipment_name,
               d ->> 'classe' AS defect_class,
               NULLIF(d ->> 'confiance','')::double precision AS raw_score,
               d -> 'boite' AS bounding_box, i.provenance
        FROM inspections i LEFT JOIN inspection_contexts c ON c.inspection_id = i.id
        CROSS JOIN LATERAL json_array_elements(COALESCE(i.detections -> 'results' -> 'defauts','[]'::json)) d
        WHERE i.archived_at IS NULL
        """)


def downgrade():
    # Preserve archived data and the additive column when reverting application code.
    pass

"""Add-only inspection events, alerts, document lifecycle and BI views."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "20261215_0001"
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    # Bootstrap new installs and safely add missing tables on existing installs.
    from app.db import Base
    from app import models  # noqa: F401
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)
    columns = {c["name"] for c in inspect(bind).get_columns("rag_documents")}
    if "active" not in columns:
        op.add_column("rag_documents", sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()))
    if "version" not in columns:
        op.add_column("rag_documents", sa.Column("version", sa.String(length=100), nullable=True))
    if bind.dialect.name == "postgresql":
        op.execute("""
        CREATE OR REPLACE VIEW bi_fact_inspections AS
        SELECT i.id AS inspection_id, i.created_at, i.status, i.conflict_flag,
               c.equipment_name, i.detections ->> 'detector' AS detector,
               COALESCE(NULLIF(i.detections -> 'results' ->> 'n_defauts','')::integer,
                        CASE WHEN i.detections ->> 'is_anomaly' = 'true' THEN 1 ELSE 0 END) AS defect_count,
               i.transcript IS NOT NULL AND i.transcript <> '' AS has_transcript
        FROM inspections i LEFT JOIN inspection_contexts c ON c.inspection_id = i.id
        """)
        op.execute("""
        CREATE OR REPLACE VIEW bi_fact_detections AS
        SELECT i.id AS inspection_id, i.created_at, c.equipment_name,
               d ->> 'classe' AS defect_class,
               NULLIF(d ->> 'confiance','')::double precision AS raw_score,
               d -> 'boite' AS bounding_box
        FROM inspections i LEFT JOIN inspection_contexts c ON c.inspection_id = i.id
        CROSS JOIN LATERAL json_array_elements(COALESCE(i.detections -> 'results' -> 'defauts','[]'::json)) d
        """)
        op.execute("""
        CREATE OR REPLACE VIEW bi_fact_processing_events AS
        SELECT id, correlation_id, inspection_id, event_type, occurred_at, duration_ms, details
        FROM processing_events
        """)

def downgrade():
    # Intentionally preserve operational/history data; reverse migrations are not destructive.
    pass

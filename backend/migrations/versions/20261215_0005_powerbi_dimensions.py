"""Additive Power BI dimensions and validation/model-signal facts."""
from alembic import op

revision = "20261215_0005"
down_revision = "20261215_0004"
branch_labels = None
depends_on = None


def upgrade():
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("""
    CREATE OR REPLACE VIEW bi_dim_equipment AS
    SELECT c.equipment_name, COUNT(DISTINCT i.id) AS inspection_count,
           MIN(i.created_at) AS first_inspection_at, MAX(i.created_at) AS last_inspection_at
    FROM inspection_contexts c JOIN inspections i ON i.id = c.inspection_id
    WHERE i.archived_at IS NULL AND NULLIF(BTRIM(c.equipment_name), '') IS NOT NULL
    GROUP BY c.equipment_name
    """)
    op.execute("""
    CREATE OR REPLACE VIEW bi_dim_date AS
    SELECT d::date AS date_key, EXTRACT(YEAR FROM d)::integer AS year,
           EXTRACT(QUARTER FROM d)::integer AS quarter,
           EXTRACT(MONTH FROM d)::integer AS month,
           TO_CHAR(d, 'YYYY-MM') AS year_month,
           EXTRACT(ISODOW FROM d)::integer AS weekday_iso
    FROM generate_series(
        COALESCE((SELECT MIN(created_at)::date FROM inspections WHERE archived_at IS NULL), CURRENT_DATE),
        COALESCE((SELECT MAX(created_at)::date FROM inspections WHERE archived_at IS NULL), CURRENT_DATE),
        INTERVAL '1 day') d
    """)
    op.execute("""
    CREATE OR REPLACE VIEW bi_fact_validations AS
    SELECT r.id AS report_id, i.id AS inspection_id, i.created_at AS inspection_at,
           rr.reviewed_at, rr.status AS review_status, rr.reviewed_by,
           c.equipment_name, i.provenance, i.conflict_flag
    FROM reports r JOIN inspections i ON i.id = r.inspection_id
    LEFT JOIN report_reviews rr ON rr.report_id = r.id
    LEFT JOIN inspection_contexts c ON c.inspection_id = i.id
    WHERE i.archived_at IS NULL
    """)
    op.execute("""
    CREATE OR REPLACE VIEW bi_fact_model_signals AS
    SELECT i.id AS inspection_id, i.created_at, c.equipment_name, i.provenance,
           'yolo'::text AS model, d ->> 'classe' AS signal_class,
           NULLIF(d ->> 'confiance', '')::double precision AS raw_score,
           d -> 'boite' AS bounding_box
    FROM inspections i LEFT JOIN inspection_contexts c ON c.inspection_id = i.id
    CROSS JOIN LATERAL json_array_elements(COALESCE(i.detections -> 'results' -> 'defauts', '[]'::json)) d
    WHERE i.archived_at IS NULL
    UNION ALL
    SELECT i.id, i.created_at, c.equipment_name, i.provenance,
           'patchcore'::text, 'anomaly_patchcore'::text,
           NULLIF(i.detections ->> 'image_score', '')::double precision,
           NULL::json
    FROM inspections i LEFT JOIN inspection_contexts c ON c.inspection_id = i.id
    WHERE i.archived_at IS NULL AND i.detections ->> 'is_anomaly' = 'true'
    """)


def downgrade():
    # Preserve analytical objects and all operational data during rollback.
    pass

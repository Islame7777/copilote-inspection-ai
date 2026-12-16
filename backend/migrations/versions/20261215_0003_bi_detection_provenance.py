"""Expose inspection provenance on the Power BI detection fact."""
from alembic import op

revision = "20261215_0003"
down_revision = "20261215_0002"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        # Append the field to preserve the existing view column order and names.
        op.execute("""
        CREATE OR REPLACE VIEW bi_fact_detections AS
        SELECT i.id AS inspection_id, i.created_at, c.equipment_name,
               d ->> 'classe' AS defect_class,
               NULLIF(d ->> 'confiance','')::double precision AS raw_score,
               d -> 'boite' AS bounding_box,
               i.provenance
        FROM inspections i LEFT JOIN inspection_contexts c ON c.inspection_id = i.id
        CROSS JOIN LATERAL json_array_elements(COALESCE(i.detections -> 'results' -> 'defauts','[]'::json)) d
        """)


def downgrade():
    # Keep the additive provenance column available if the migration is rolled back.
    pass

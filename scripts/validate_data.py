"""Validate the stored inspection export without changing the database."""
import json
import os
import urllib.request

from app.data_quality import validate_inspection_export


def main():
    base_url = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
    headers = {}
    api_key = os.getenv("API_KEY", "").strip()
    if api_key:
        headers["X-API-Key"] = api_key
    request = urllib.request.Request(base_url + "/inspections?limit=500", headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        payload = json.load(response)
    records = payload.get("inspections", [])
    columns = [{key: row.get(key) for key in ("id", "status", "provenance", "conflict_flag")}
               for row in records]
    validated = validate_inspection_export(columns)
    print(json.dumps({"rows_validated": len(validated),
                      "status_counts": validated["status"].value_counts().to_dict(),
                      "provenance_counts": validated["provenance"].value_counts().to_dict(),
                      "conflict_count": int(validated["conflict_flag"].sum())},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

"""Write the API's OpenAPI schema to the frontend, which generates its TypeScript types from it.

Run from backend/ after changing any endpoint or schema:
    python -m scripts.export_openapi
    (cd ../frontend && npm run gen:api)

tests/test_openapi_export.py fails if the committed file is out of date, so the
frontend's types can't silently drift from the API.
"""

import json
import sys
from pathlib import Path

OUTPUT = Path(__file__).resolve().parents[2] / "frontend" / "src" / "api" / "openapi.json"


def render() -> str:
    from main import app

    return json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"


def main() -> int:
    OUTPUT.write_text(render(), encoding="utf-8")
    print(f"Wrote {OUTPUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

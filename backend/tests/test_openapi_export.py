from scripts.export_openapi import OUTPUT, render


def test_frontend_api_schema_is_up_to_date():
    assert OUTPUT.exists(), "Run: python -m scripts.export_openapi"
    assert OUTPUT.read_text(encoding="utf-8") == render(), (
        "The API changed. Run `python -m scripts.export_openapi` in backend/, "
        "then `npm run gen:api` in frontend/."
    )

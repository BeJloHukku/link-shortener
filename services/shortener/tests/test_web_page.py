from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url

from shortener.main import create_app


def test_cabinet_page_and_assets_are_served_on_the_api_origin():
    app = create_app(make_url("postgresql+asyncpg://localhost/shortener"))
    with TestClient(app) as client:
        response = client.get("/")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/html")
        assert 'id="login-form"' in response.text
        assert 'id="edit-form"' in response.text
        assert 'id="stats-table"' in response.text

        for name, kind in (
            ("styles.css", "text/css"),
            ("controller.js", "javascript"),
            ("view.js", "javascript"),
            ("model.js", "javascript"),
        ):
            asset = client.get(f"/internal/web/{name}")
            assert asset.status_code == 200
            assert kind in asset.headers["content-type"]

        assert client.get("/internal/web/missing.js").status_code == 404
        assert app.openapi()["paths"]["/{code}"]["get"]["responses"]["302"]
        assert "/" not in app.openapi()["paths"]

import httpx2

import harness_builder
from src import create_app


async def test_healthz_reports_ok_and_version() -> None:
    transport = httpx2.ASGITransport(app=create_app())
    async with httpx2.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": harness_builder.__version__}

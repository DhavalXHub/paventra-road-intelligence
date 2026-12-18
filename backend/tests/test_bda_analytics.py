"""Integration tests for coordinator-only offline BDA analytics."""

import pytest
from pathlib import Path
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.security import create_access_token, hash_password
from app.db.database import AsyncSessionLocal, init_db
from app.main import app
from app.models.user import User, UserRole


@pytest_asyncio.fixture(autouse=True)
async def setup_bda_test_user():
    await init_db()
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(User).where(User.email == "bda_coord@paventra.local"))
        if result.scalar_one_or_none() is None:
            db.add(
                User(
                    email="bda_coord@paventra.local",
                    full_name="BDA Coordinator",
                    hashed_password=hash_password("BdaCoordPass123!"),
                    role=UserRole.COORDINATOR,
                )
            )
            await db.commit()


async def _client_with_role(email: str = "bda_coord@paventra.local"):
    async with AsyncSessionLocal() as db:
        user = (await db.execute(select(User).where(User.email == email))).scalar_one()
        token = create_access_token(user.id)
    client = AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={"Authorization": "Bearer " + token},
    )
    return client


@pytest.mark.asyncio
async def test_bda_dataset_outputs_are_available_to_coordinator():
    client = await _client_with_role()
    try:
        summary = await client.get("/api/v1/bda/dataset-summary")
        classes = await client.get("/api/v1/bda/class-distribution")
        top_images = await client.get("/api/v1/bda/top-images")
        bbox = await client.get("/api/v1/bda/bbox-summary")
        benchmark = await client.get("/api/v1/bda/benchmark")
        assert summary.status_code == 200
        assert summary.json()["total_images"] == 7706
        assert summary.json()["total_annotations"] == 8203
        assert classes.status_code == 200
        assert sum(row["annotation_count"] for row in classes.json()) == 8203
        assert top_images.status_code == 200
        assert bbox.status_code == 200
        assert benchmark.status_code == 200
        assert benchmark.json()["results_equivalent"] is True
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_bda_outputs_require_coordinator_authentication():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/v1/bda/dataset-summary")
        assert response.status_code == 401


@pytest.mark.asyncio
async def test_bda_extended_endpoints_available_to_coordinator():
    processed = Path(__file__).resolve().parents[2] / "bda" / "outputs" / "processed" / "image_records.csv"
    if not processed.exists():
        pytest.skip("record-level RDD2022-derived tables are not part of the public source (regenerate with the bda/ pipeline)")
    client = await _client_with_role()
    try:
        # Inspection
        insp = await client.get("/api/v1/bda/inspection")
        assert insp.status_code == 200
        assert insp.json()["total_images"] == 7706
        assert insp.json()["empty_xml_count"] == 3921

        # Preprocessing summary
        prep = await client.get("/api/v1/bda/preprocessing")
        assert prep.status_code == 200
        assert prep.json()["image_records"] == 7706
        assert prep.json()["object_records"] == 8203

        # Records (images)
        rec_img = await client.get("/api/v1/bda/records?record_type=images&page=1&page_size=10")
        assert rec_img.status_code == 200
        data_img = rec_img.json()
        assert data_img["total"] == 7706
        assert len(data_img["items"]) == 10

        # Records (objects)
        rec_obj = await client.get("/api/v1/bda/records?record_type=objects&page=1&page_size=10")
        assert rec_obj.status_code == 200
        data_obj = rec_obj.json()
        assert data_obj["total"] == 8203
        assert len(data_obj["items"]) == 10

        # Records filter by damage_class
        rec_d40 = await client.get("/api/v1/bda/records?record_type=objects&damage_class=D40&page_size=5")
        assert rec_d40.status_code == 200
        assert rec_d40.json()["total"] == 3187

        # Image detail
        detail = await client.get("/api/v1/bda/image-detail/India_000001")
        assert detail.status_code == 200
        assert detail.json()["image_id"] == "India_000001"

        # CSV Export
        export = await client.get("/api/v1/bda/export?record_type=images&limit=5")
        assert export.status_code == 200
        assert "text/csv" in export.headers["content-type"]
        assert "attachment" in export.headers.get("content-disposition", "")

        # Advanced Analytics
        adv = await client.get("/api/v1/bda/advanced-analytics")
        assert adv.status_code == 200
        adv_data = adv.json()
        assert "D40" in adv_data["class_statistics"]
        assert adv_data["total_images"] == 7706
        assert adv_data["total_annotations"] == 8203
        assert adv_data["class_imbalance_ratio"] > 0
        assert adv_data["dominant_class"] == "D40"

        # Processing Status
        status = await client.get("/api/v1/bda/processing-status")
        assert status.status_code == 200
        status_data = status.json()
        assert len(status_data["pipeline_stages"]) == 8
        assert status_data["spark"]["results_equivalent"] is True
    finally:
        await client.aclose()


@pytest.mark.asyncio
async def test_bda_extended_endpoints_require_auth():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        for ep in ["/api/v1/bda/inspection", "/api/v1/bda/records", "/api/v1/bda/advanced-analytics", "/api/v1/bda/processing-status"]:
            res = await client.get(ep)
            assert res.status_code == 401

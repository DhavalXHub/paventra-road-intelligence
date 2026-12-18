"""Free-text and numeric inputs of the public report form are validated at the API boundary.

Regression: description / address_hint / submitter_email / location accuracy were stored unchecked. SQLite
ignores column sizes, PostgreSQL (the production database) raises a DB error -> HTTP 500 for an address hint
over 512 characters or an e-mail over 255, an invalid e-mail was stored and used for the rate-limit key, and
a NaN accuracy was written to the database.
"""
import pytest
from sqlalchemy import func, select

from app.api.v1.reports import (
    MAX_ADDRESS_HINT_CHARS,
    MAX_DESCRIPTION_CHARS,
    validate_submission_text,
)
from app.db.database import AsyncSessionLocal
from app.models.report import Report
from support import client, image_files

BASE = {"latitude": "12.97", "longitude": "77.59", "damage_type": "pothole"}


async def _post(**overrides):
    data = {**BASE, **overrides}
    async with client() as c:
        return await c.post("/api/v1/reports", data=data, files=image_files())


async def _count_reports() -> int:
    async with AsyncSessionLocal() as db:
        return (await db.execute(select(func.count()).select_from(Report))).scalar()


@pytest.mark.parametrize("field,value,reason", [
    ("description", "x" * (MAX_DESCRIPTION_CHARS + 1), "Description"),
    ("address_hint", "x" * (MAX_ADDRESS_HINT_CHARS + 1), "Address hint"),
    ("submitter_email", "not-an-email", "e-mail"),
    ("submitter_email", "a@b", "e-mail"),
    ("submitter_email", ("x" * 250) + "@example.com", "e-mail"),
    ("location_accuracy_meters", "nan", "accuracy"),
    ("location_accuracy_meters", "-5", "accuracy"),
    ("location_accuracy_meters", "1e12", "accuracy"),
])
async def test_invalid_text_and_numbers_are_rejected_with_a_readable_400(field, value, reason):
    before = await _count_reports()
    res = await _post(**{field: value})
    assert res.status_code == 400, res.text
    assert isinstance(res.json()["detail"], str) and reason.lower() in res.json()["detail"].lower()
    assert await _count_reports() == before            # nothing persisted


async def test_limits_are_inclusive_and_values_are_normalised():
    res = await _post(description="d" * MAX_DESCRIPTION_CHARS, address_hint="a" * MAX_ADDRESS_HINT_CHARS,
                      submitter_email="  Reporter@Example.COM ", location_accuracy_meters="12.5")
    assert res.status_code == 201, res.text
    async with AsyncSessionLocal() as db:
        report = (await db.execute(select(Report).where(Report.public_ref == res.json()["public_ref"]))).scalar_one()
    assert report.submitter_email == "reporter@example.com"
    assert len(report.address_hint) == MAX_ADDRESS_HINT_CHARS


async def test_optional_fields_may_be_omitted_or_blank():
    res = await _post(description="   ", address_hint="", submitter_email="")
    assert res.status_code == 201
    async with AsyncSessionLocal() as db:
        report = (await db.execute(select(Report).where(Report.public_ref == res.json()["public_ref"]))).scalar_one()
    assert report.description is None and report.address_hint is None and report.submitter_email is None


def test_validator_is_a_pure_function():
    assert validate_submission_text(None, None, None, None) == (None, None, None)
    assert validate_submission_text(" hi ", " there ", "A@B.co", 0.0) == ("hi", "there", "a@b.co")

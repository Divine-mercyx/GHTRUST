"""Personal loans run for at least 3 months (GH Trust's rule and Google Play's personal loan
policy); business financing (business, LPO and cluster loans) is exempt."""

from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.core.errors import AppError
from app.modules.loans.constants import min_tenure_months
from app.modules.loans.models import LoanApplication, LoanProduct
from app.modules.loans.servicing import validate_terms
from tests.integration.test_disbursement_lifecycle import complete_draft, submitted_application
from tests.integration.test_loan_products_api import NEW_PRODUCT
from tests.integration.test_loan_workflow_api import _customer_token, _seed


def test_which_products_count_as_personal():
    for code in ("payday_loan", "study_loan", "asset_loan", "a_product_staff_add_later"):
        assert min_tenure_months(code) == 3
    for code in ("business_loan", "lpo_invoice_financing", "cluster_group_loan"):
        assert min_tenure_months(code) == 1


def _application(code: str, months: int):
    product = SimpleNamespace(code=code, max_tenure_days=None, repayment_cadence_options=["monthly"])
    return SimpleNamespace(
        product=product, approved_tenure_months=months, product_data={}, universal_form={}, repayment_cadence=None
    )


def test_no_offer_or_payout_below_three_months():
    """validate_terms backs the customer's offer, the staff preview and disbursement."""
    with pytest.raises(AppError) as err:
        validate_terms(_application("payday_loan", 2))
    assert "minimum of 3 months" in err.value.detail
    assert validate_terms(_application("payday_loan", 3))[0] == 3
    assert validate_terms(_application("business_loan", 1))[0] == 1


async def _as_payday(db_session, app_id: str) -> None:
    payday = (await db_session.execute(select(LoanProduct).where(LoanProduct.code == "payday_loan"))).scalar_one()
    application = await db_session.get(LoanApplication, app_id)
    application.product_id = payday.id
    await db_session.commit()


async def test_products_tell_the_app_their_minimum(api_client, db_session):
    await _seed(db_session)
    headers = {"Authorization": f"Bearer {await _customer_token(api_client)}"}
    products = {p["code"]: p for p in (await api_client.get("/api/v1/loans/products", headers=headers)).json()}
    assert products["payday_loan"]["min_tenure_months"] == 3
    assert products["business_loan"]["min_tenure_months"] == 1


async def test_customer_cant_submit_a_two_month_personal_loan(api_client, db_session):
    app_id, headers = await complete_draft(api_client, db_session, tenure=2)
    await _as_payday(db_session, app_id)

    res = await api_client.post(f"/api/v1/loans/me/applications/{app_id}/submit", headers=headers)
    assert res.status_code == 422, res.text
    assert any("minimum of 3 months" in e for e in res.json()["errors"])


async def test_business_loans_can_still_be_one_month(api_client, db_session):
    app_id, headers = await complete_draft(api_client, db_session, tenure=1)
    res = await api_client.post(f"/api/v1/loans/me/applications/{app_id}/submit", headers=headers)
    assert res.status_code == 200, res.text


async def test_staff_cant_approve_a_shorter_term(api_client, db_session, admin_headers):
    app_id = await submitted_application(api_client, db_session, tenure=6)
    await _as_payday(db_session, app_id)
    url = f"/api/v1/admin/loans/applications/{app_id}/status"

    res = await api_client.patch(url, json={"tenure_months": 2}, headers=admin_headers)
    assert res.status_code == 422 and "minimum tenure is 3 months" in res.json()["detail"]
    assert (await api_client.patch(url, json={"tenure_months": 3}, headers=admin_headers)).status_code == 200


async def test_new_products_must_allow_three_months(api_client, db_session, admin_headers):
    await _seed(db_session)
    res = await api_client.post(
        "/api/v1/admin/loans/products", json={**NEW_PRODUCT, "max_tenure_days": 60}, headers=admin_headers
    )
    assert res.status_code == 422 and "at least 3 months" in res.json()["detail"]

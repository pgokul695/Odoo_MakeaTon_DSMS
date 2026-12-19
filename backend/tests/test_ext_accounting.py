from tests.test_foundation import login


def test_advanced_accounting_trial_balance_gst_and_credit_notes(client, db):
    s1 = login(client, "owner", "firstgear")

    # Disabled -> 403
    assert client.get(f"/api/v1/schools/{s1['id']}/accounting/trial-balance").status_code == 403

    # Enable accounting_advanced
    assert (
        client.put(
            f"/api/v1/schools/{s1['id']}/extensions/accounting_advanced",
            json={"enabled": True},
        ).status_code
        == 200
    )

    tb = client.get(f"/api/v1/schools/{s1['id']}/accounting/trial-balance")
    assert tb.status_code == 200
    tb_body = tb.json()
    assert tb_body["total_debit_paise"] == tb_body["total_credit_paise"]

    gst = client.get(f"/api/v1/schools/{s1['id']}/accounting/gst-summary")
    assert gst.status_code == 200

    # Issue a credit note on an unpaid invoice if present
    invs = client.get(f"/api/v1/schools/{s1['id']}/invoices/paged").json()["items"]
    unpaid = next((i for i in invs if i["total_paise"] - i["paid_paise"] >= 5000), None)
    if unpaid:
        cn = client.post(
            f"/api/v1/schools/{s1['id']}/accounting/credit-notes",
            json={
                "invoice_id": unpaid["id"],
                "amount_paise": 5000,
                "reason": "Goodwill fee adjustment",
            },
        )
        assert cn.status_code == 201, cn.text
        tb2 = client.get(f"/api/v1/schools/{s1['id']}/accounting/trial-balance").json()
        assert tb2["total_debit_paise"] == tb2["total_credit_paise"]

    # Non-owner/admin denied
    login(client, "arya", "firstgear")
    assert client.get(f"/api/v1/schools/{s1['id']}/accounting/trial-balance").status_code == 403

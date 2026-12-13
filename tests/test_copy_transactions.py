"""
Deep copy of a customer: the new account gets every transaction of the old one. CT-01 ... CT-08.
  * EDI: paid and unpaid rows are copied (date, amount, mode, status); the new balance = its loan - what is PAID;
  * IOP: interest rows are copied with the principal each carried; principal_paid of the new account is NOT moved (the form already
    carries the old account's figure), and deleting a copied row later takes its principal back off as usual;
  * the old account is untouched; refused (nothing copied) when the new account already has transactions, is the same account or is missing.
"""
from sqlalchemy import text

from tests.test_bulk_delete_transactions import edi_customer, edi_state, edi_sync, edi_txn, iop_customer, iop_state, iop_txn

EDI = "/api/transactions/edi/copy"
IOP = "/api/transactions/iop/copy"


def rows(conn, table, cid, cols):
    return [tuple(r) for r in conn.execute(text(f"SELECT {cols} FROM {table} WHERE customer_id=:c ORDER BY collection_date, transaction_id"), {"c": cid})]


def test_ct01_edi_every_row_is_copied_and_the_balance_follows(client, conn):
    edi_customer(conn, 1, 10000)
    edi_txn(conn, 1, "2026-10-01", 200)
    edi_txn(conn, 1, "2026-10-02", 300, mode="UPI")
    edi_txn(conn, 1, "2026-10-03", 500, status="UNPAID")
    edi_sync(conn, 1)
    edi_customer(conn, 2, 10000)
    r = client.post(EDI, json={"from_customer_id": 1, "to_customer_id": 2})
    assert r.status_code == 200 and r.json() == {"copied": 3}
    cols = "collection_date, amount, payment_mode, payment_status"
    assert rows(conn, "tbl_edi_transactions", 2, cols) == rows(conn, "tbl_edi_transactions", 1, cols)
    assert edi_state(conn, 2) == (9500.0, 3)                                # 10,000 - 200 - 300 (the unpaid 500 does not count)
    assert edi_state(conn, 1) == (9500.0, 3)                                # the old account is untouched


def test_ct02_edi_the_new_balance_uses_the_new_loan(client, conn):
    edi_customer(conn, 1, 10000)
    edi_txn(conn, 1, "2026-10-01", 1000)
    edi_sync(conn, 1)
    edi_customer(conn, 2, 15000)
    client.post(EDI, json={"from_customer_id": 1, "to_customer_id": 2})
    assert edi_state(conn, 2) == (14000.0, 1)


def test_ct03_iop_rows_keep_their_principal_and_principal_paid_does_not_move(client, conn):
    iop_customer(conn, 1, 20000, paid=5000)
    iop_txn(conn, 1, "2026-10-01", 600, principal=5000)
    iop_txn(conn, 1, "2026-10-11", 600, status="UNPAID")
    iop_customer(conn, 2, 20000, paid=5000)                                # the copy form carried the old principal paid
    r = client.post(IOP, json={"from_customer_id": 1, "to_customer_id": 2})
    assert r.json() == {"copied": 2}
    cols = "collection_date, amount, payment_mode, payment_status, principal_amount"
    assert rows(conn, "tbl_iop_transactions", 2, cols) == rows(conn, "tbl_iop_transactions", 1, cols)
    assert iop_state(conn, 2) == (5000.0, 15000.0, 2)
    assert iop_state(conn, 1) == (5000.0, 15000.0, 2)


def test_ct04_iop_deleting_a_copied_row_takes_its_principal_back_off_the_copy_only(client, conn):
    iop_customer(conn, 1, 20000, paid=5000)
    iop_txn(conn, 1, "2026-10-01", 600, principal=5000)
    iop_customer(conn, 2, 20000, paid=5000)
    client.post(IOP, json={"from_customer_id": 1, "to_customer_id": 2})
    tid = conn.execute(text("SELECT transaction_id FROM tbl_iop_transactions WHERE customer_id=2")).scalar()
    assert client.post("/api/transactions/iop/bulk-delete", json={"customer_id": 2, "ids": [tid]}).json() == {"deleted": 1}
    assert iop_state(conn, 2) == (0.0, 20000.0, 0)
    assert iop_state(conn, 1) == (5000.0, 15000.0, 1)


def test_ct05_refused_when_the_new_account_already_has_transactions(client, conn):
    edi_customer(conn, 1, 10000)
    edi_txn(conn, 1, "2026-10-01", 200)
    edi_customer(conn, 2, 10000)
    assert client.post(EDI, json={"from_customer_id": 1, "to_customer_id": 2}).status_code == 200
    again = client.post(EDI, json={"from_customer_id": 1, "to_customer_id": 2})          # a retry / double click
    assert again.status_code == 409 and "already has transactions" in again.json()["detail"]
    assert edi_state(conn, 2)[1] == 1


def test_ct06_refused_onto_itself_or_a_missing_account(client, conn):
    edi_customer(conn, 1, 10000)
    edi_txn(conn, 1, "2026-10-01", 200)
    assert client.post(EDI, json={"from_customer_id": 1, "to_customer_id": 1}).status_code == 400
    assert client.post(EDI, json={"from_customer_id": 1, "to_customer_id": 99}).status_code == 404
    assert client.post(IOP, json={"from_customer_id": 1, "to_customer_id": 2}).status_code == 404     # no IOP customers at all
    assert edi_state(conn, 1) == (10000.0, 1)


def test_ct07_an_account_with_no_transactions_copies_nothing(client, conn):
    edi_customer(conn, 1, 10000)
    edi_customer(conn, 2, 10000)
    assert client.post(EDI, json={"from_customer_id": 1, "to_customer_id": 2}).json() == {"copied": 0}
    assert edi_state(conn, 2) == (10000.0, 0)


def test_ct08_needs_a_login(conn):
    from fastapi.testclient import TestClient
    from app.api.deps import get_current_user
    from app.main import app
    app.dependency_overrides.pop(get_current_user, None)
    r = TestClient(app).post(EDI, json={"from_customer_id": 1, "to_customer_id": 2})
    assert r.status_code in (401, 403)

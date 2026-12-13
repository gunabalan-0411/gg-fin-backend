"""
GET /api/transactions/next-open-date: the first day with nothing recorded after the last day that has any transaction (EDI or IOP,
paid or unpaid). The customer form's Start Date calendar opens on it. NO-01 ... NO-03.
"""
from tests.test_bulk_delete_transactions import edi_customer, edi_txn, iop_customer, iop_txn

URL = "/api/transactions/next-open-date"


def test_no01_nothing_recorded_yet(client, conn):
    assert client.get(URL).json() == {"last_recorded": None, "next_date": None}


def test_no02_the_day_after_the_latest_of_edi_and_iop(client, conn):
    edi_customer(conn, 1)
    iop_customer(conn, 2)
    edi_txn(conn, 1, "2026-11-20", 200)
    iop_txn(conn, 2, "2026-11-21", 600)
    edi_txn(conn, 1, "2026-11-19", 200)
    assert client.get(URL).json() == {"last_recorded": "2026-11-21", "next_date": "2026-11-22"}


def test_no03_an_unpaid_row_counts_as_recorded_and_month_end_rolls_over(client, conn):
    edi_customer(conn, 1)
    edi_txn(conn, 1, "2026-11-30", 500, status="UNPAID")
    assert client.get(URL).json()["next_date"] == "2026-12-01"

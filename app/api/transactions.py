from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session

from app.api.deps import get_current_user
from app.core.database import get_session
from app.schemas.transaction import (
    EdiTransactionCreate, EdiTransactionRead, EdiTransactionUpdate,
    IopTransactionCreate, IopTransactionRead, IopTransactionUpdate,
)
from app.services.transaction_service import BulkDeleteError, CopyTransactionsError, EdiTransactionService, IopTransactionService

router = APIRouter()


class BulkDeleteBody(BaseModel):
    """The transactions of ONE customer to delete together (the customer's transaction list: select rows, Delete selected)."""
    customer_id: int
    ids: list[int] = Field(min_length=1, max_length=2000)


class CopyBody(BaseModel):
    """Deep copy of a customer: every transaction of the old account is added to the new one (which must have none yet)."""
    from_customer_id: int
    to_customer_id: int


@router.get("/next-open-date")
def next_open_date(session: Session = Depends(get_session), _=Depends(get_current_user)):
    """The first day with no transaction recorded after the last one that has any (EDI or IOP, paid or not): the day the next sheet
    is about to be entered for. The customer form's Start Date calendar opens on it and highlights it. Nothing recorded yet -> null."""
    from datetime import timedelta
    from sqlmodel import func, select
    from app.models.transaction import EdiTransaction, IopTransaction
    last_edi = session.exec(select(func.max(EdiTransaction.collection_date))).one()
    last_iop = session.exec(select(func.max(IopTransaction.collection_date))).one()
    last = max((d for d in (last_edi, last_iop) if d is not None), default=None)
    return {"last_recorded": last.isoformat() if last else None,
            "next_date": (last + timedelta(days=1)).isoformat() if last else None}


# ── EDI ────────────────────────────────────────────────────────────────────
@router.get("/edi", response_model=list[EdiTransactionRead])
def list_edi(
    collection_date: date,
    session: Session = Depends(get_session),
    _=Depends(get_current_user),
):
    return EdiTransactionService(session).list_by_date(collection_date)


@router.post("/edi", response_model=EdiTransactionRead, status_code=201)
def create_edi(
    payload: EdiTransactionCreate,
    session: Session = Depends(get_session),
    _=Depends(get_current_user),
):
    return EdiTransactionService(session).create(payload)


@router.patch("/edi/{transaction_id}", response_model=EdiTransactionRead)
def update_edi(
    transaction_id: int,
    payload: EdiTransactionUpdate,
    session: Session = Depends(get_session),
    _=Depends(get_current_user),
):
    result = EdiTransactionService(session).update(transaction_id, payload)
    if not result:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return result


@router.delete("/edi/{transaction_id}", status_code=204)
def delete_edi(
    transaction_id: int,
    session: Session = Depends(get_session),
    _=Depends(get_current_user),
):
    if not EdiTransactionService(session).delete(transaction_id):
        raise HTTPException(status_code=404, detail="Transaction not found")


# ── IOP ────────────────────────────────────────────────────────────────────
@router.get("/iop", response_model=list[IopTransactionRead])
def list_iop(
    collection_date: date,
    session: Session = Depends(get_session),
    _=Depends(get_current_user),
):
    return IopTransactionService(session).list_by_date(collection_date)


@router.post("/iop", response_model=IopTransactionRead, status_code=201)
def create_iop(
    payload: IopTransactionCreate,
    session: Session = Depends(get_session),
    _=Depends(get_current_user),
):
    return IopTransactionService(session).create(payload)


@router.patch("/iop/{transaction_id}", response_model=IopTransactionRead)
def update_iop(
    transaction_id: int,
    payload: IopTransactionUpdate,
    session: Session = Depends(get_session),
    _=Depends(get_current_user),
):
    result = IopTransactionService(session).update(transaction_id, payload)
    if not result:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return result


@router.delete("/iop/{transaction_id}", status_code=204)
def delete_iop(
    transaction_id: int,
    session: Session = Depends(get_session),
    _=Depends(get_current_user),
):
    if not IopTransactionService(session).delete(transaction_id):
        raise HTTPException(status_code=404, detail="Transaction not found")


# ── Bulk delete (a customer's transaction list: select rows -> Delete selected) ────────────────────────
@router.post("/edi/bulk-delete")
def bulk_delete_edi(body: BulkDeleteBody, session: Session = Depends(get_session), _=Depends(get_current_user)):
    try:
        return {"deleted": EdiTransactionService(session).delete_many(body.customer_id, body.ids)}
    except BulkDeleteError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/iop/bulk-delete")
def bulk_delete_iop(body: BulkDeleteBody, session: Session = Depends(get_session), _=Depends(get_current_user)):
    try:
        return {"deleted": IopTransactionService(session).delete_many(body.customer_id, body.ids)}
    except BulkDeleteError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ── Deep copy (Customers -> Copy -> "Deep copy": the new account gets the old one's transactions too) ─────────────────────
@router.post("/edi/copy")
def copy_edi(body: CopyBody, session: Session = Depends(get_session), _=Depends(get_current_user)):
    try:
        return {"copied": EdiTransactionService(session).copy_all(body.from_customer_id, body.to_customer_id)}
    except CopyTransactionsError as e:
        raise HTTPException(status_code=e.status, detail=str(e))


@router.post("/iop/copy")
def copy_iop(body: CopyBody, session: Session = Depends(get_session), _=Depends(get_current_user)):
    try:
        return {"copied": IopTransactionService(session).copy_all(body.from_customer_id, body.to_customer_id)}
    except CopyTransactionsError as e:
        raise HTTPException(status_code=e.status, detail=str(e))

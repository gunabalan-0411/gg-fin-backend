from datetime import date
from decimal import Decimal
from sqlmodel import Session, select, func

from app.repositories.transaction_repo import EdiTransactionRepo, IopTransactionRepo
from app.services import iop_split_service
from app.schemas.transaction import (
    EdiTransactionCreate, EdiTransactionUpdate,
    IopTransactionCreate, IopTransactionUpdate,
)


BULK_DELETE_MISMATCH = "Some of those transactions do not belong to this customer or were already deleted. Nothing was deleted."


class BulkDeleteError(Exception):
    """A bulk delete named a transaction that is not the customer's (or is gone): refused as a whole."""


class CopyTransactionsError(Exception):
    """A deep copy that cannot be done; `status` is the HTTP status to answer with. Nothing was copied."""
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _copy_transactions(session: Session, customer_model, txn_model, from_id: int, to_id: int, fields: tuple[str, ...]) -> list:
    """Every transaction of `from_id` (paid and unpaid) added again for `to_id` - the "Deep copy" of a customer. Checks first, so a
    refused copy adds nothing: both accounts must exist, be different, and the new one must not have any transactions yet
    (a second copy - a retry or a double click - would count every payment twice)."""
    if from_id == to_id:
        raise CopyTransactionsError("An account cannot be copied onto itself.")
    if session.get(customer_model, from_id) is None or session.get(customer_model, to_id) is None:
        raise CopyTransactionsError("Customer not found.", 404)
    has_any = session.exec(select(func.count()).select_from(txn_model).where(txn_model.customer_id == to_id)).one()
    if has_any:
        raise CopyTransactionsError(f"#{to_id} already has transactions, so nothing was copied (they would be counted twice).", 409)
    source = session.exec(
        select(txn_model).where(txn_model.customer_id == from_id).order_by(txn_model.collection_date, txn_model.transaction_id)
    ).all()
    copies = [txn_model(customer_id=to_id, **{f: getattr(t, f) for f in fields}) for t in source]
    for c in copies:
        session.add(c)
    session.flush()
    return copies


def _sync_edi_balance(session: Session, customer_id: int) -> None:
    from app.models.customer import EdiCustomer
    from app.models.transaction import EdiTransaction

    customer = session.get(EdiCustomer, customer_id)
    if not customer:
        return
    paid_sum = session.exec(
        select(func.coalesce(func.sum(EdiTransaction.amount), 0))
        .where(EdiTransaction.customer_id == customer_id)
        .where(EdiTransaction.payment_status == "PAID")
    ).one()
    customer.outstanding_balance = (customer.loan_amount or Decimal(0)) - Decimal(str(paid_sum))
    session.add(customer)


class EdiTransactionService:
    def __init__(self, session: Session):
        self.session = session
        self.repo = EdiTransactionRepo(session)

    def list_by_date(self, collection_date: date):
        return self.repo.get_by_date(collection_date)

    def list_by_customer(self, customer_id: int):
        return self.repo.get_by_customer(customer_id)

    def get(self, transaction_id: int):
        return self.repo.get_by_id(transaction_id)

    def create(self, payload: EdiTransactionCreate):
        txn = self.repo.create(payload.model_dump())
        _sync_edi_balance(self.session, txn.customer_id)
        self.session.commit()
        return txn

    def update(self, transaction_id: int, payload: EdiTransactionUpdate):
        txn = self.repo.get_by_id(transaction_id)
        if not txn:
            return None
        txn = self.repo.update(txn, payload.model_dump(exclude_none=True))
        _sync_edi_balance(self.session, txn.customer_id)
        self.session.commit()
        return txn

    def delete(self, transaction_id: int) -> bool:
        txn = self.repo.get_by_id(transaction_id)
        if not txn:
            return False
        customer_id = txn.customer_id
        self.repo.delete(txn)
        _sync_edi_balance(self.session, customer_id)
        self.session.commit()
        return True

    def delete_many(self, customer_id: int, ids: list[int]) -> int:
        """Delete several of ONE customer's transactions together (all or nothing), then re-sync the balance once. Returns how many were deleted;
        raises BulkDeleteError (nothing deleted) when an id is not this customer's (or is already gone)."""
        from app.models.transaction import EdiTransaction
        wanted = set(ids)
        found = self.session.exec(
            select(EdiTransaction).where(EdiTransaction.customer_id == customer_id, EdiTransaction.transaction_id.in_(wanted))
        ).all()
        if len(found) != len(wanted):
            raise BulkDeleteError(BULK_DELETE_MISMATCH)
        for t in found:
            self.session.delete(t)
        self.session.flush()
        _sync_edi_balance(self.session, customer_id)
        self.session.commit()
        return len(found)

    def copy_all(self, from_customer_id: int, to_customer_id: int) -> int:
        """Deep copy: the old account's transactions added to the new one; the new balance is then worked out from them, as always
        for EDI (loan - what is PAID). Raises CopyTransactionsError (nothing copied). Returns how many were copied."""
        from app.models.customer import EdiCustomer
        from app.models.transaction import EdiTransaction
        copies = _copy_transactions(self.session, EdiCustomer, EdiTransaction, from_customer_id, to_customer_id,
                                    ("collection_date", "amount", "payment_mode", "payment_status"))
        _sync_edi_balance(self.session, to_customer_id)
        self.session.commit()
        return len(copies)

    def upsert(self, customer_id: int, collection_date: date, amount: float, payment_mode: str = "CASH", is_paid: bool = True):
        status = "PAID" if is_paid else "UNPAID"
        existing = self.repo.get_by_customer_date_and_mode(customer_id, collection_date, payment_mode)
        if existing:
            self.repo.update(existing, {"amount": amount, "payment_status": status})
        else:
            self.repo.create({
                "customer_id": customer_id,
                "collection_date": collection_date,
                "amount": amount,
                "payment_mode": payment_mode,
                "payment_status": status,
            })
        _sync_edi_balance(self.session, customer_id)
        self.session.commit()
        return self.repo.get_by_customer_date_and_mode(customer_id, collection_date, payment_mode)


class IopTransactionService:
    def __init__(self, session: Session):
        self.session = session
        self.repo = IopTransactionRepo(session)

    def list_by_date(self, collection_date: date):
        return self.repo.get_by_date(collection_date)

    def list_by_customer(self, customer_id: int):
        return self.repo.get_by_customer(customer_id)

    def get(self, transaction_id: int):
        return self.repo.get_by_id(transaction_id)

    def create(self, payload: IopTransactionCreate):
        return self.repo.create(payload.model_dump())

    def update(self, transaction_id: int, payload: IopTransactionUpdate):
        txn = self.repo.get_by_id(transaction_id)
        if not txn:
            return None
        data = payload.model_dump(exclude_none=True)
        if data.get("payment_status") == "UNPAID" and (txn.principal_amount or 0) > 0:
            # an unpaid collection brought no principal: take back what it had added (the interest stays as the user set it)
            iop_split_service.apply_delta(self.session, txn.customer_id, -Decimal(str(txn.principal_amount)))
            data["principal_amount"] = Decimal(0)
        return self.repo.update(txn, data)

    def delete(self, transaction_id: int) -> bool:
        txn = self.repo.get_by_id(transaction_id)
        if not txn:
            return False
        if (txn.principal_amount or 0) > 0:
            iop_split_service.apply_delta(self.session, txn.customer_id, -Decimal(str(txn.principal_amount)))   # its principal goes with it
        self.repo.delete(txn)
        return True

    def delete_many(self, customer_id: int, ids: list[int]) -> int:
        """Delete several of ONE customer's collections together (all or nothing). The principal they had added goes back off the customer
        (principal_paid and the balance move once, by the total). Raises BulkDeleteError (nothing deleted) when an id is not this customer's."""
        from app.models.transaction import IopTransaction
        wanted = set(ids)
        found = self.session.exec(
            select(IopTransaction).where(IopTransaction.customer_id == customer_id, IopTransaction.transaction_id.in_(wanted))
        ).all()
        if len(found) != len(wanted):
            raise BulkDeleteError(BULK_DELETE_MISMATCH)
        principal = sum((Decimal(str(t.principal_amount or 0)) for t in found), Decimal(0))
        iop_split_service.apply_delta(self.session, customer_id, -principal)
        for t in found:
            self.session.delete(t)
        self.session.commit()
        return len(found)

    def copy_all(self, from_customer_id: int, to_customer_id: int) -> int:
        """Deep copy: the old account's collections (interest + the principal each one carried) added to the new one. principal_paid is
        NOT moved here: the copy form already carries the old account's principal paid (which may also hold principal entered by hand),
        so adding the collections' principal again would count it twice. Deleting a copied collection later takes its principal back
        off, as for any collection. Raises CopyTransactionsError (nothing copied)."""
        from app.models.customer import IopCustomer
        from app.models.transaction import IopTransaction
        copies = _copy_transactions(self.session, IopCustomer, IopTransaction, from_customer_id, to_customer_id,
                                    ("collection_date", "amount", "payment_mode", "payment_status", "principal_amount"))
        self.session.commit()
        return len(copies)

    def upsert(self, customer_id: int, collection_date: date, amount: float, payment_mode: str = "CASH", is_paid: bool = True,
               principal: Decimal | float | int = 0):
        """`amount` is the INTEREST of the collection; `principal` (if any) is added to the customer's principal_paid - only the
        difference from what this transaction already added (a re-submit of the same sheet adds nothing twice)."""
        status = "PAID" if is_paid else "UNPAID"
        new_principal = Decimal(str(principal or 0)) if is_paid else Decimal(0)
        existing = self.repo.get_by_customer_date_and_mode(customer_id, collection_date, payment_mode)
        old_principal = Decimal(str(existing.principal_amount or 0)) if existing else Decimal(0)
        iop_split_service.apply_delta(self.session, customer_id, new_principal - old_principal)
        if existing:
            return self.repo.update(existing, {"amount": amount, "payment_status": status, "principal_amount": new_principal})
        return self.repo.create({
            "customer_id": customer_id,
            "collection_date": collection_date,
            "amount": amount,
            "payment_mode": payment_mode,
            "payment_status": status,
            "principal_amount": new_principal,
        })

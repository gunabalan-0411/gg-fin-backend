"""
Personal Finance records that belong to ONE login (user_id) and are never shown to another: savings accounts, friendly lends, friendly borrows (money the person owes), gifts received, investments, money-move actions (a to-do list).
"""
import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import Index, UniqueConstraint, text
from sqlmodel import Field, SQLModel


class PersonalSaving(SQLModel, table=True):
    __tablename__ = "tbl_personal_saving"

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(index=True)
    amount: Decimal = Field(decimal_places=2, max_digits=14)          # the balance last recorded
    bank: str
    account_name: str
    balance_date: datetime.date                                       # the day that balance was recorded
    notes: Optional[str] = None


class PersonalLend(SQLModel, table=True):
    __tablename__ = "tbl_personal_lend"

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(index=True)
    to_whom: str
    amount: Decimal = Field(decimal_places=2, max_digits=14)
    follow_up_date: Optional[datetime.date] = Field(default=None, index=True)    # when to ask for it back
    is_settled: bool = Field(default=False)
    notes: Optional[str] = None


class PersonalGift(SQLModel, table=True):
    __tablename__ = "tbl_personal_gift"

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(index=True)
    gift_type: str                                                    # money | gold | other
    amount: Optional[Decimal] = Field(default=None, decimal_places=2, max_digits=14)      # money: how much (rupees)
    gold_grams: Optional[Decimal] = Field(default=None, decimal_places=3, max_digits=10)  # gold: how much (grams)
    item_name: Optional[str] = None                                   # other: what the gift is
    occasion: Optional[str] = None
    gift_from: Optional[str] = None
    received_date: Optional[datetime.date] = Field(default=None, index=True)
    notes: Optional[str] = None


class PersonalBorrow(SQLModel, table=True):
    __tablename__ = "tbl_personal_borrow"

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(index=True)
    from_whom: str                                                    # who the person owes
    amount: Decimal = Field(decimal_places=2, max_digits=14)
    pay_back_date: Optional[datetime.date] = Field(default=None, index=True)    # when it is to be paid back
    is_settled: bool = Field(default=False)
    notes: Optional[str] = None


class PersonalInvestment(SQLModel, table=True):
    __tablename__ = "tbl_personal_investment"

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(index=True)
    name: str
    inv_type: str                                                     # stocks | mutual_fund | fixed_deposit | gold | chit | other
    amount: Decimal = Field(decimal_places=2, max_digits=14)          # invested
    current_value: Optional[Decimal] = Field(default=None, decimal_places=2, max_digits=14)   # worth now, when known
    invested_date: Optional[datetime.date] = Field(default=None, index=True)
    notes: Optional[str] = None


class PersonalBudget(SQLModel, table=True):
    """What one person plans to spend in a month on one TOP-LEVEL expense category (the same amount every month)."""
    __tablename__ = "tbl_personal_budget"
    __table_args__ = (UniqueConstraint("user_id", "category_id", name="uq_personal_budget_user_category"),)

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(index=True)
    category_id: int = Field(index=True)                              # a top-level tbl_expense_category id
    amount: Decimal = Field(decimal_places=2, max_digits=14)
    # The first month this budget counted: unspent (or overspent) amounts roll forward from here, never from before it.
    start_month: datetime.date = Field(default_factory=lambda: datetime.date.today().replace(day=1))


class PersonalAccount(SQLModel, table=True):
    """An account used ONLY for expenses (a bank account, a wallet ...). Its balance in TickBook should equal the bank's."""
    __tablename__ = "tbl_personal_account"
    __table_args__ = (Index("uq_personal_account_user_name", "user_id", text("lower(name)"), unique=True),)

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(index=True)
    name: str
    opening_balance: Decimal = Field(default=0, decimal_places=2, max_digits=14)   # what it held at the START of opening_date
    opening_date: datetime.date                                                   # funds and expenses from this day on count


class PersonalAccountEntry(SQLModel, table=True):
    """Money put into an account ('fund') or a correction found when matching with the bank ('adjustment', may be negative)."""
    __tablename__ = "tbl_personal_account_entry"

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(index=True)
    account_id: int = Field(index=True)
    date: datetime.date = Field(index=True)
    amount: Decimal = Field(decimal_places=2, max_digits=14)                       # funds are > 0; adjustments are signed
    kind: str = "fund"                                                            # fund | adjustment
    notes: Optional[str] = None


class PersonalActionNote(SQLModel, table=True):
    """The one free-text note a person keeps beside their Actions checklist."""
    __tablename__ = "tbl_personal_action_note"

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(unique=True, index=True)
    text: str = ""


class PersonalAction(SQLModel, table=True):
    """One step of the person's money-move checklist (e.g. 'Akka's EMI', HDFC -> Akka, 21,000). Shown in the order it was added."""
    __tablename__ = "tbl_personal_action"

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(index=True)
    action: str
    from_account: Optional[str] = None                                # where the money leaves (free text: 'Gu HDFC')
    to_account: Optional[str] = None                                  # where it goes
    amount: Decimal = Field(default=0, decimal_places=2, max_digits=14)
    balance: Optional[Decimal] = Field(default=None, decimal_places=2, max_digits=14)   # what is left / expected after, when known
    is_done: bool = Field(default=False)
    done_on: Optional[datetime.date] = None                           # the day it was ticked; a tick older than the current month-end cycle no longer counts

"""
Personal Finance > Actions: the person's money-move checklist (Actions / From / To / Amount / Balance / Status). Every row belongs to one login. PA-01 ... PA-14.
"""
import pytest

from app.api.deps import get_current_user
from app.main import app
from app.models.user import User

P = "/api/personal"


def as_user(uid: int):
    app.dependency_overrides[get_current_user] = lambda: User(id=uid, username=f"user{uid}", hashed_password="x")


@pytest.fixture(autouse=True)
def _back_to_user_one(client):
    as_user(1)
    yield
    as_user(1)


def act(client, **over):
    body = {"action": "Loan EMI", "from_account": "Bank A", "to_account": "Lender", "amount": 21000, **over}
    return client.post(f"{P}/actions", json=body)


def test_an_action_keeps_every_column(client):                                                         # PA-01
    r = act(client, balance=137000, is_done=True)
    assert r.status_code == 201, r.text
    got = r.json()
    assert (got["action"], got["from_account"], got["to_account"], got["amount"], got["balance"], got["is_done"]) == \
        ("Loan EMI", "Bank A", "Lender", "21000.00", "137000.00", True)


def test_an_action_needs_a_name_and_no_negative_amount_zero_and_blanks_are_fine(client):             # PA-02
    assert act(client, action=" ").status_code == 422
    assert act(client, amount=-1).status_code == 422
    r = act(client, amount=0, from_account=None, to_account="  ", balance=None)
    assert r.status_code == 201
    assert (r.json()["amount"], r.json()["from_account"], r.json()["to_account"], r.json()["balance"]) == ("0.00", None, None, None)


def test_actions_come_back_in_the_order_they_were_added(client):                                     # PA-03
    for n in ("one", "two", "three"):
        act(client, action=n)
    assert [a["action"] for a in client.get(f"{P}/actions").json()] == ["one", "two", "three"]


def test_status_can_be_ticked_and_unticked_without_touching_the_rest(client):                       # PA-04
    rid = act(client).json()["id"]
    r = client.patch(f"{P}/actions/{rid}", json={"is_done": True})
    assert r.status_code == 200 and r.json()["is_done"] is True and r.json()["amount"] == "21000.00"
    assert client.patch(f"{P}/actions/{rid}", json={"is_done": False}).json()["is_done"] is False


def test_an_action_can_be_edited_cleared_and_deleted(client):                                       # PA-05
    rid = act(client, balance=5).json()["id"]
    r = client.patch(f"{P}/actions/{rid}", json={"amount": 22000, "to_account": "", "balance": None})
    assert r.status_code == 200
    assert (r.json()["amount"], r.json()["to_account"], r.json()["balance"]) == ("22000.00", None, None)
    assert client.patch(f"{P}/actions/{rid}", json={"action": ""}).status_code == 422
    assert client.delete(f"{P}/actions/{rid}").status_code == 204
    assert client.get(f"{P}/actions").json() == []


def test_another_login_sees_none_of_them_and_cannot_change_them(client):                            # PA-06
    rid = act(client).json()["id"]
    as_user(2)
    assert client.get(f"{P}/actions").json() == []
    assert client.patch(f"{P}/actions/{rid}", json={"is_done": True}).status_code == 404
    assert client.delete(f"{P}/actions/{rid}").status_code == 404
    as_user(1)
    assert client.get(f"{P}/actions").json()[0]["is_done"] is False


# ── the checklist starts again after each month's last working day ────────────────────────────────────────
def test_the_last_working_day_skips_weekends(client):                                                # PA-08
    from datetime import date
    from app.api.personal_records import last_working_day
    assert last_working_day(2026, 11) == date(2026, 11, 30)       # a Monday
    assert last_working_day(2026, 10) == date(2026, 10, 30)       # 31 Oct is a Saturday
    assert last_working_day(2026, 5) == date(2026, 5, 29)         # 31 May is a Sunday
    assert last_working_day(2026, 12) == date(2026, 12, 31)       # December rolls the year correctly
    assert last_working_day(2028, 2) == date(2028, 2, 29)         # leap year


def test_a_new_cycle_starts_the_day_after_the_last_working_day(client):                              # PA-09
    from datetime import date
    from app.api.personal_records import action_cycle_start
    assert action_cycle_start(date(2026, 11, 30)) == date(2026, 10, 31)    # on the last working day itself the old ticks still stand
    assert action_cycle_start(date(2026, 12, 1)) == date(2026, 12, 1)      # the next day they are cleared
    assert action_cycle_start(date(2026, 11, 15)) == date(2026, 10, 31)
    assert action_cycle_start(date(2026, 10, 30)) == date(2026, 10, 1)
    assert action_cycle_start(date(2026, 10, 31)) == date(2026, 10, 31)    # a Saturday after the last working day (30th)
    assert action_cycle_start(date(2027, 1, 1)) == date(2027, 1, 1)


def test_ticks_from_before_the_last_month_end_are_cleared_when_the_list_is_read(client, session):    # PA-10
    from datetime import date, timedelta
    from app.api.personal_records import action_cycle_start
    from app.models.personal_records import PersonalAction
    start = action_cycle_start(date.today())
    fresh = act(client, action="ticked this cycle").json()["id"]
    stale = act(client, action="ticked last cycle").json()["id"]
    unknown = act(client, action="ticked, no date").json()["id"]
    for rid in (fresh, stale, unknown):
        client.patch(f"{P}/actions/{rid}", json={"is_done": True})
    for rid, day in ((fresh, start), (stale, start - timedelta(days=1)), (unknown, None)):
        row = session.get(PersonalAction, rid)
        row.done_on = day
        session.add(row)
    session.commit()
    got = {a["action"]: a["is_done"] for a in client.get(f"{P}/actions").json()}
    assert got == {"ticked this cycle": True, "ticked last cycle": False, "ticked, no date": False}
    session.expire_all()
    assert session.get(PersonalAction, stale).done_on is None             # cleared for good, not just hidden


def test_ticking_remembers_the_day_and_unticking_forgets_it(client, session):                        # PA-11
    from datetime import date
    from app.models.personal_records import PersonalAction
    rid = act(client, is_done=True).json()["id"]                         # added already done
    assert session.get(PersonalAction, rid).done_on == date.today()
    client.patch(f"{P}/actions/{rid}", json={"is_done": False})
    session.expire_all()
    assert session.get(PersonalAction, rid).done_on is None
    client.patch(f"{P}/actions/{rid}", json={"is_done": True})
    session.expire_all()
    assert session.get(PersonalAction, rid).done_on == date.today()


def test_untick_all_clears_only_my_ticks(client):                                                    # PA-12
    for n in ("a", "b"):
        client.patch(f"{P}/actions/{act(client, action=n).json()['id']}", json={"is_done": True})
    as_user(2)
    other = act(client, action="theirs", is_done=True).json()["id"]
    as_user(1)
    r = client.post(f"{P}/actions/untick-all")
    assert r.status_code == 200 and [a["is_done"] for a in r.json()] == [False, False]
    as_user(2)
    assert client.get(f"{P}/actions").json()[0]["is_done"] is True and client.get(f"{P}/actions").json()[0]["id"] == other


# ── the note beside the checklist ─────────────────────────────────────────────────────────────────────────
def test_the_note_starts_empty_is_saved_replaced_and_cleared(client):                                # PA-13
    assert client.get(f"{P}/action-note").json() == {"text": ""}
    assert client.put(f"{P}/action-note", json={"text": "Rent first, then the EMIs"}).json() == {"text": "Rent first, then the EMIs"}
    assert client.get(f"{P}/action-note").json()["text"] == "Rent first, then the EMIs"
    assert client.put(f"{P}/action-note", json={"text": "changed"}).status_code == 200          # saving again replaces, it does not add a second note
    assert client.get(f"{P}/action-note").json()["text"] == "changed"
    assert client.put(f"{P}/action-note", json={"text": ""}).json() == {"text": ""}
    assert client.get(f"{P}/action-note").json() == {"text": ""}


def test_a_note_is_private_and_limited_in_length(client):                                            # PA-14
    client.put(f"{P}/action-note", json={"text": "mine"})
    as_user(2)
    assert client.get(f"{P}/action-note").json() == {"text": ""}
    client.put(f"{P}/action-note", json={"text": "theirs"})
    as_user(1)
    assert client.get(f"{P}/action-note").json()["text"] == "mine"
    assert client.put(f"{P}/action-note", json={"text": "x" * 10001}).status_code == 422
    assert client.put(f"{P}/action-note", json={"text": "x" * 10000}).status_code == 200

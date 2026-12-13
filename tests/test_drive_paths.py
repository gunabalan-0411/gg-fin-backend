"""
Drive folders live under My Drive / Business / Tickbook (moved there by the user, 2026-12-13). DP-01 ... DP-03.
Saving must find the MOVED folders and never create a second gg_fin / fintech at the top of My Drive.
"""
from app.services import drive_service
from app.services.backup_service import BackupService
from tests.fake_drive import FakeDrive


def moved_tree():
    """My Drive / Business / Tickbook / {gg_fin / db_bck_up, fintech}, as the user has it now."""
    d = FakeDrive()
    mk = lambda name, parent: d.create({"name": name, "parents": [parent]}).execute()["id"]  # noqa: E731
    business = mk("Business", "root")
    tickbook = mk("Tickbook", business)
    gg_fin = mk("gg_fin", tickbook)
    mk("fintech", tickbook)
    db_bck_up = mk("db_bck_up", gg_fin)
    return d, db_bck_up


def test_db_backups_go_to_the_moved_folder_and_nothing_new_is_made(client):                    # DP-01
    d, db_bck_up = moved_tree()
    before = d.folders()
    assert drive_service._get_folder_by_path(d, drive_service._FOLDER_PATH) == db_bck_up
    assert d.folders() == before                                                               # found, not created


def test_table_backups_go_under_the_moved_gg_fin(client, session):                              # DP-02
    d, _ = moved_tree()
    fid = BackupService(session)._ensure_drive_folders(d)
    assert d._path(fid) == "Business/Tickbook/gg_fin/backup/all_tables"
    assert "gg_fin" not in d.folders()                                                          # no second gg_fin at the top


def test_the_base_is_business_then_tickbook(client):                                            # DP-03
    assert drive_service.DRIVE_BASE == ["Business", "Tickbook"]
    assert drive_service._FOLDER_PATH == ["Business", "Tickbook", "gg_fin", "db_bck_up"]

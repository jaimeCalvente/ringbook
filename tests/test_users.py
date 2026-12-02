import pytest
from conftest import PASSWORD, login

from ringbook import users
from ringbook.store import connect, migrate
from ringbook.users import UserError, add_user, authenticate, delete_user, list_users, set_disabled, set_password


def db_of(client):
    return client.app.state.workspace.active.db


def assert_signed_out(client):
    assert client.get("/api/inbox").status_code == 401
    assert client.get("/api/session").json()["signed_in"] is False


def test_a_disabled_users_existing_session_is_rejected_on_the_next_request(client_for):
    client = client_for()
    login(client, "jonas")
    assert client.get("/api/inbox").status_code == 200
    set_disabled(db_of(client), "jonas", True)
    assert_signed_out(client)
    refused = client.post("/api/login", json={"username": "jonas", "password": PASSWORD})
    assert refused.status_code == 401
    assert authenticate(db_of(client), "jonas", PASSWORD) is None


def test_enabling_again_allows_sign_in_but_does_not_revive_the_old_session(client_for):
    client = client_for()
    login(client, "jonas")
    cookie = client.cookies.get("ringbook_session")
    set_disabled(db_of(client), "jonas", True)
    set_disabled(db_of(client), "jonas", False)
    assert_signed_out(client)
    client.cookies.set("ringbook_session", cookie)
    assert client.get("/api/inbox").status_code == 401
    client.cookies.clear()
    login(client, "jonas")
    assert client.get("/api/inbox").status_code == 200


def test_a_password_change_signs_the_user_out_everywhere(client_for):
    client = client_for()
    login(client, "jonas")
    other_device = client.cookies.get("ringbook_session")
    set_password(db_of(client), "jonas", "a-brand-new-password")
    assert_signed_out(client)
    client.cookies.clear()
    client.cookies.set("ringbook_session", other_device)
    assert client.get("/api/inbox").status_code == 401
    client.cookies.clear()
    assert client.post("/api/login", json={"username": "jonas", "password": PASSWORD}).status_code == 401
    ok = client.post("/api/login", json={"username": "jonas", "password": "a-brand-new-password"})
    assert ok.status_code == 200


def test_deleting_a_user_ends_their_session_and_other_sessions_are_untouched(client_for):
    client = client_for()
    login(client, "jonas")
    delete_user(db_of(client), "jonas")
    assert_signed_out(client)
    assert [u["username"] for u in list_users(db_of(client))] == ["anke"]


def test_other_users_sessions_survive_a_change_to_someone_else(client_for):
    client = client_for()
    login(client, "anke")
    set_password(db_of(client), "jonas", "another-long-password")
    assert client.get("/api/inbox").status_code == 200


def test_replacing_an_account_through_add_user_also_ends_its_sessions(client_for):
    client = client_for()
    login(client, "jonas")
    add_user(db_of(client), "jonas", "Jonas Brandt", "admin", PASSWORD)
    assert_signed_out(client)


def test_usernames_with_dots_can_hold_a_session(client_for):
    client = client_for()
    add_user(db_of(client), "a.kuehn", "Anke K", "staff", PASSWORD)
    login(client, "a.kuehn")
    assert client.get("/api/inbox").status_code == 200


def test_the_last_active_admin_cannot_be_disabled_or_deleted(client_for):
    client = client_for()
    db = db_of(client)
    with pytest.raises(UserError, match="only active admin"):
        set_disabled(db, "anke", True)
    with pytest.raises(UserError, match="only active admin"):
        delete_user(db, "anke")
    add_user(db, "second", "Second Admin", "admin", PASSWORD)
    set_disabled(db, "anke", True)
    with pytest.raises(UserError, match="only active admin"):
        delete_user(db, "second")


def test_unknown_accounts_and_short_passwords_are_refused(client_for):
    client = client_for()
    db = db_of(client)
    with pytest.raises(UserError, match="no account"):
        set_disabled(db, "nobody", True)
    with pytest.raises(UserError, match="10 characters"):
        set_password(db, "jonas", "short")


def test_account_changes_are_audited_without_secrets(client_for):
    client = client_for()
    db = db_of(client)
    set_password(db, "jonas", "another-long-password")
    set_disabled(db, "jonas", True)
    with connect(db) as conn:
        rows = conn.execute("SELECT actor, action, detail FROM audit ORDER BY id").fetchall()
    assert [r["action"] for r in rows] == ["user.password_changed", "user.disabled"]
    assert all(r["actor"] == "cli" and "password" not in r["detail"] for r in rows)


@pytest.fixture
def cli(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("RINGBOOK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("RINGBOOK_NEW_PASSWORD", "cli-password-123")

    def run(*argv):
        code = users.main(list(argv))
        captured = capsys.readouterr()
        return code, captured.out, captured.err

    return run, tmp_path / "ringbook.db"


def test_command_line_add_list_disable_enable_set_password_delete(cli):
    run, db = cli
    assert run("add", "anke", "Anke Kühn", "--role", "admin")[0] == 0
    assert run("add", "jonas", "Jonas Brandt")[0] == 0
    code, _, err = run("add", "jonas", "Jonas Again")
    assert code == 1 and "already exists" in err
    code, out, _ = run("list")
    assert "anke" in out and "admin" in out and "jonas" in out and "active" in out
    assert authenticate(db, "jonas", "cli-password-123")

    assert run("disable", "jonas")[0] == 0
    assert "disabled" in run("list")[1]
    assert authenticate(db, "jonas", "cli-password-123") is None
    assert run("enable", "jonas")[0] == 0
    assert authenticate(db, "jonas", "cli-password-123")

    assert run("set-password", "jonas")[0] == 0
    code, _, err = run("delete", "jonas")
    assert code == 1 and "--yes" in err and len(list_users(db)) == 2
    assert run("delete", "jonas", "--yes")[0] == 0
    assert [u["username"] for u in list_users(db)] == ["anke"]
    code, _, err = run("disable", "anke")
    assert code == 1 and "only active admin" in err


def test_old_user_tables_get_session_columns_on_migrate(tmp_path):
    import sqlite3

    db = tmp_path / "old.db"
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE users (username TEXT PRIMARY KEY, display_name TEXT NOT NULL,"
                     " role TEXT NOT NULL, password_hash TEXT NOT NULL, created_at TEXT NOT NULL)")
        conn.execute("INSERT INTO users VALUES ('anke', 'Anke', 'admin', 'x', '2026-01-01')")
    migrate(db)
    with connect(db) as conn:
        row = conn.execute("SELECT session_version, disabled FROM users").fetchone()
    assert (row["session_version"], row["disabled"]) == (1, 0)

"""The double-click launcher's decisions (launch.py), including the Windows-only parsing."""
import launch as LA


def test_packages_reinstall_only_when_requirements_change():
    assert LA.needs_install(b"fastapi\n", None)                 # never installed
    assert LA.needs_install(b"fastapi\nnew\n", b"fastapi\n")    # requirements changed
    assert not LA.needs_install(b"fastapi\n", b"fastapi\n")


def test_env_must_have_a_real_username_and_password():
    assert not LA.env_is_filled(open(".env.example").read())        # the template as shipped
    assert not LA.env_is_filled("ROBINHOOD_USERNAME=a@b.com\nROBINHOOD_PASSWORD=\n")
    assert not LA.env_is_filled("# ROBINHOOD_USERNAME=a@b.com\n# ROBINHOOD_PASSWORD=x\n")
    assert LA.env_is_filled('ROBINHOOD_USERNAME = a@b.com\nROBINHOOD_PASSWORD="p=w"\nROBINHOOD_TOTP_SECRET=\n')


def test_reuses_its_own_server_wherever_it_runs():
    # someone else's ledger on 8788, ours on 8789, 8790 free
    assert LA.pick_port({8788: "theirs", 8789: "mine", 8790: None}, "mine") == (8789, True)


def test_starts_on_the_first_free_port_never_on_someone_elses():
    assert LA.pick_port({8788: None, 8789: None}, "mine") == (8788, False)
    # 8788: another account's ledger; 8789: some other app (answers, but no ledger id)
    assert LA.pick_port({8788: "theirs", 8789: "?", 8790: None}, "mine") == (8790, False)
    assert LA.pick_port({8788: "theirs", 8789: "?"}, "mine") == (None, False)


def test_pidfile_remembers_the_port_and_reads_old_files():
    assert LA.parse_pidfile("4120 8789") == (4120, 8789)
    assert LA.parse_pidfile("4120\n") == (4120, 8788)          # written by older versions
    assert LA.parse_pidfile("garbage") is None

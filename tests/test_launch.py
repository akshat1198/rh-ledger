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


def test_finds_the_windows_server_to_restart_from_netstat():
    out = """
Active Connections

  Proto  Local Address          Foreign Address        State           PID
  TCP    127.0.0.1:8788         0.0.0.0:0              LISTENING       4120
  TCP    127.0.0.1:8788         127.0.0.1:51000        ESTABLISHED     4120
  TCP    127.0.0.1:87880        0.0.0.0:0              LISTENING       999
  TCP    0.0.0.0:8788           0.0.0.0:0              LISTENING       777
  TCP    127.0.0.1:5000         0.0.0.0:0              LISTENING       555
"""
    assert LA.listening_pids_windows(out, 8788) == {4120}

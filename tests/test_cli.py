"""Command line interface."""

from __future__ import annotations

import pytest

from gtnh_launcher import cli, paths
from gtnh_launcher.instances import read_instance

from conftest import write_gtnh_instance
from test_packs import pack_server  # noqa: F401  (fixture: a local GTNH download server)


def run(*argv: str) -> int:
    return cli.run(list(argv))


def test_version_and_paths(capsys):
    with pytest.raises(SystemExit) as stop:
        run("--version")
    assert stop.value.code == 0 and "GTNH Launcher" in capsys.readouterr().out
    assert run("paths") == 0
    assert str(paths.instances_dir()) in capsys.readouterr().out


def test_accounts_lifecycle(capsys):
    assert run("accounts", "add-offline", "Steve") == 0
    assert run("accounts", "add-offline", "Alex_1") == 0
    assert run("accounts", "list") == 0
    out = capsys.readouterr().out
    assert "Steve" in out and "Alex_1" in out and "offline" in out
    assert run("accounts", "use", "steve") == 0  # names are matched case-insensitively
    assert run("accounts", "remove", "Steve") == 0
    assert run("accounts", "add-offline", "no") == 1  # invalid name
    assert "3-16" in capsys.readouterr().err


def test_launch_dry_run_prints_the_command_without_downloading(capsys):
    write_gtnh_instance(paths.instances_dir(), "GT New Horizons 2.8.4")
    assert run("accounts", "add-offline", "Steve") == 0
    capsys.readouterr()
    assert run("launch", "--dry-run", "--server", "mc.example.com:25570") == 0
    out = capsys.readouterr().out
    assert "MainStartOnFirstThread" in out and "--username Steve" in out
    assert "--server mc.example.com --port 25570" in out
    assert not list(paths.libraries_dir().iterdir())  # nothing was fetched


def test_launch_without_an_installed_version_explains_what_to_do(capsys):
    assert run("launch", "--dry-run") == 1
    assert "install" in capsys.readouterr().err


def test_install_and_update_through_the_cli(pack_server, capsys):  # noqa: F811
    assert run("install", "2.8.0") == 0
    assert run("instances") == 0
    assert "GT New Horizons 2.8.0" in capsys.readouterr().out
    old = paths.instances_dir() / "GT New Horizons 2.8.0"
    (old / ".minecraft" / "saves" / "W").mkdir(parents=True)
    (old / ".minecraft" / "saves" / "W" / "level.dat").write_text("world")

    assert run("update", "2.9.0", "--from", "GT New Horizons 2.8.0", "--optional", "pollution") == 0
    new = read_instance(paths.instances_dir() / "GT New Horizons 2.9.0")
    assert new is not None and (new.game_dir / "saves" / "W" / "level.dat").read_text() == "world"
    assert run("update", "2.9.0", "--from", "GT New Horizons 2.8.0", "--optional", "bogus") == 1


def test_skipping_a_major_version_is_refused(pack_server, capsys):  # noqa: F811
    write_gtnh_instance(paths.instances_dir(), "GT New Horizons 2.6.1")
    assert run("update", "2.9.0", "--from", "GT New Horizons 2.6.1") == 1
    assert "--force" in capsys.readouterr().err


def test_unknown_version_is_reported(pack_server, capsys):  # noqa: F811
    assert run("install", "9.9.9") == 1
    assert "9.9.9" in capsys.readouterr().err


def test_selftest_passes(capsys):
    assert run("selftest") == 0
    assert "FAIL" not in capsys.readouterr().out

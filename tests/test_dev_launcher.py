"""Regression checks for virtual-environment reload loops."""

from pathlib import Path

import pytest
from uvicorn import Config
from uvicorn.supervisors.watchfilesreload import FileFilter

import run


@pytest.mark.parametrize("directory", [".venv", "venv"])
def test_virtual_environment_changes_do_not_restart_server(directory, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    options = run.server_options(reload=True)
    file_filter = FileFilter(Config("main:app", **options))
    changed = run.PROJECT_DIR / directory / "Lib/site-packages/bcrypt/__init__.py"
    assert not file_filter(changed)
    assert all(Path(path).is_absolute() for path in options["reload_excludes"])


def test_application_source_changes_still_restart_server():
    file_filter = FileFilter(Config("main:app", **run.server_options(reload=True)))
    assert file_filter(run.PROJECT_DIR / "main.py")
    assert file_filter(run.PROJECT_DIR / "app/payments/providers/sandbox.py")


def test_reload_is_disabled_by_default_without_watcher_configuration():
    options = run.server_options(port=8766)
    assert options == {"host": "127.0.0.1", "port": 8766, "reload": False}


@pytest.mark.parametrize(
    ("arguments", "expected_reload"),
    [([], False), (["--reload"], True), (["--no-reload"], False)],
)
def test_launcher_only_reloads_when_requested(arguments, expected_reload, monkeypatch):
    calls = []
    monkeypatch.setattr("sys.argv", ["run.py", "--port", "8766", *arguments])
    monkeypatch.setattr(run.uvicorn, "run", lambda app, **options: calls.append((app, options)))

    run.main()

    assert calls == [("main:app", run.server_options(port=8766, reload=expected_reload))]

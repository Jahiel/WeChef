import pytest
from test_sync import FakeReader, FakeSource, _refs

from wechef.cli import _run_sync, main
from wechef.config import Settings
from wechef.sync import SyncLock

POST = "https://www.tiktok.com/@chef/video/7000000000000000009"


@pytest.fixture
def settings(data_dir):
    return Settings(data_dir=data_dir, _env_file=None)


@pytest.fixture
def clean_env(tmp_path, monkeypatch):
    """No repo `.env`, no DATA_DIR or GEMINI_API_KEY from the developer's shell."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DATA_DIR", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)


def test_run_sync_returns_0_when_nothing_failed(settings, capsys):
    source = FakeSource({"1": "photo", "2": "photo"})
    assert _run_sync(settings, _refs("1", "2"), source, FakeReader()) == 0
    out = capsys.readouterr().out
    assert "2 importée(s) à relire, 0 déjà connue(s), 0 échec(s)." in out


def test_run_sync_returns_1_on_failure(settings, capsys):
    source = FakeSource({"1": "photo"}, fail={"1"})
    assert _run_sync(settings, _refs("1"), source, FakeReader()) == 1
    assert "échec 1 : téléchargement échoué" in capsys.readouterr().out


def test_main_returns_2_without_configuration(clean_env, capsys):
    assert main(["build"]) == 2
    assert "DATA_DIR" in capsys.readouterr().err


def test_sync_without_url_needs_a_stored_collection(clean_env, data_dir, monkeypatch, capsys):
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    assert main(["sync"]) == 1
    assert "aucune collection enregistrée" in capsys.readouterr().err
    assert main(["sync", "https://evil.com/?tiktok.com"]) == 1
    assert "URL TikTok attendue" in capsys.readouterr().err


def test_add_needs_no_api_key_and_respects_the_lock(clean_env, data_dir, monkeypatch, capsys):
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    with SyncLock(data_dir):
        assert main(["add", POST]) == 1
    assert "déjà en cours" in capsys.readouterr().err

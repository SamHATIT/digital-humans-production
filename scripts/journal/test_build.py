"""Cle Ghost lue dans backend/.env, echec signale une seule fois (panne du 06/09 au 23/12/2026).
Usage : python3 -m pytest scripts/journal/test_build.py"""
import importlib.util
import re
from pathlib import Path

import pytest
import requests

SRC = Path(__file__).with_name("build.py")


@pytest.fixture
def b(tmp_path, monkeypatch):
    monkeypatch.delenv("GHOST_CONTENT_KEY", raising=False)
    spec = importlib.util.spec_from_file_location("journal_build", SRC)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    env = tmp_path / ".env"
    env.write_text('GHOST_ADMIN_KEY=x:y\nGHOST_CONTENT_KEY="abc123"\nTELEGRAM_BOT_TOKEN=t0k\nTELEGRAM_CHAT_ID=42\n')
    monkeypatch.setattr(m, "ENV_FILE", env, raising=False)
    monkeypatch.setattr(m, "TEMOIN_ECHEC", tmp_path / "en-echec", raising=False)
    monkeypatch.setattr("sys.argv", ["build.py"])
    m.envois = []
    monkeypatch.setattr(requests, "post", lambda url, **k: m.envois.append((url, k)) or type("R", (), {"raise_for_status": lambda s: None})())
    return m


def casse(*a, **k):
    raise requests.HTTPError("401 for url: https://g/?key=abc123&limit=50")


def test_aucune_cle_en_dur():
    assert not re.search(r"[\"'][0-9a-f]{26}[\"']", SRC.read_text())


def test_cle_lue_dans_env(b):
    assert b.cle_contenu() == "abc123"


def test_environnement_prioritaire(b, monkeypatch):
    monkeypatch.setenv("GHOST_CONTENT_KEY", "autre")
    assert b.cle_contenu() == "autre"


def test_cle_absente_arret_explicite(b):
    b.ENV_FILE.write_text("GHOST_ADMIN_KEY=x\n")
    with pytest.raises(RuntimeError, match="GHOST_CONTENT_KEY"):
        b.cle_contenu()


def test_echec_alerte_une_fois_sans_cle_et_code_1(b, monkeypatch, capsys):
    monkeypatch.setattr(b, "build", casse)
    for _ in range(3):
        with pytest.raises(SystemExit) as e:
            b.main()
        assert e.value.code == 1
    assert len(b.envois) == 1
    s = capsys.readouterr()
    assert "abc123" not in str(b.envois[0][1]) and "abc123" not in s.out + s.err


def test_alerte_non_partie_est_retentee(b, monkeypatch):
    monkeypatch.setattr(b, "build", casse)
    n = []
    monkeypatch.setattr(requests, "post", lambda *a, **k: n.append(1) or casse())
    for _ in range(2):
        with pytest.raises(SystemExit):
            b.main()
    assert len(n) == 2


def test_retablissement_signale_puis_silence(b, monkeypatch):
    b.TEMOIN_ECHEC.write_text("x")
    monkeypatch.setattr(b, "build", lambda verbose=False: None)
    b.main()
    b.main()
    assert len(b.envois) == 1 and not b.TEMOIN_ECHEC.exists()


def test_succes_sans_alerte(b, monkeypatch):
    monkeypatch.setattr(b, "build", lambda verbose=False: None)
    b.main()
    assert b.envois == []

"""1.0.0: Schluessel je Konto fuer die Schnittstelle /api/v1 (nur Tourakel)."""
import hashlib
import json
import stat

import pytest

import admin
import apikeys
import auth
import mydata
import purge
from test_admin import env  # noqa: F401 – Fixture


def test_anlegen_und_pruefen(env, data_dir):  # noqa: F811
    k = apikeys.create("olaf", "Mein Skript")
    assert k["key"].startswith("tourakel_") and len(k["key"]) >= 52
    assert k["key"] not in (data_dir / "apikeys.json").read_text()
    assert stat.S_IMODE((data_dir / "apikeys.json").stat().st_mode) == 0o600
    assert apikeys.list_("olaf")[0]["used"] is None
    assert apikeys.user_of(k["key"], "tourakel") == "olaf"
    assert apikeys.list_("olaf")[0]["used"]
    assert apikeys.user_of(k["key"], "ride") is None
    assert apikeys.user_of(k["key"] + "x", "tourakel") is None and apikeys.user_of("", "tourakel") is None
    assert set(apikeys.list_("olaf")[0]) == {"id", "name", "created", "used"}


def test_grenze_und_name(env):  # noqa: F811
    for i in range(5):
        apikeys.create("olaf", f"k{i}")
    with pytest.raises(apikeys.KeyError_, match="5"):
        apikeys.create("olaf", "k6")
    for name in ("", "  ", "x" * 41, None, "\ud800"):
        with pytest.raises(apikeys.KeyError_):
            apikeys.create("bofh", name)


def test_neues_passwort_macht_ungueltig(env):  # noqa: F811
    k = apikeys.create("olaf", "a")
    admin.set_own_password("olaf", "ganz-neues-passwort-1")
    assert apikeys.user_of(k["key"], "tourakel") is None and apikeys.list_("olaf") == []


def test_konto_gesperrt(env):  # noqa: F811
    k = apikeys.create("olaf", "a")
    data = auth.read_disk()
    data["olaf"]["locked"] = True
    auth.save_users(data)
    assert apikeys.user_of(k["key"], "tourakel") is None


def test_loeschen_nur_eigene(env):  # noqa: F811
    k = apikeys.create("olaf", "a")
    assert not apikeys.delete("bofh", k["id"])
    assert apikeys.delete("olaf", k["id"]) and apikeys.user_of(k["key"], "tourakel") is None


def test_kaputte_datei_sperrt_nur_aus(env, data_dir):  # noqa: F811
    (data_dir / "apikeys.json").write_text("{kaputt")
    assert apikeys.user_of("tourakel_x", "tourakel") is None and apikeys.list_("olaf") == []
    for fn in (lambda: apikeys.create("olaf", "a"), lambda: apikeys.delete("olaf", "x"), lambda: apikeys.forget_user("olaf")):
        with pytest.raises(apikeys.KeyError_):   # nie mit einer fast leeren Datei ueberschreiben
            fn()
    assert (data_dir / "apikeys.json").read_text() == "{kaputt"


def test_purge_und_meine_daten(env):  # noqa: F811
    k = apikeys.create("olaf", "Mein Skript")
    raw = json.dumps(mydata.export("olaf"))
    assert "Mein Skript" in raw and k["key"] not in raw and hashlib.sha256(k["key"].encode()).hexdigest() not in raw
    labels = {app: [x["label"] for x in mydata.overview("olaf", app)["gespeichert"]] for app in ("tourakel", "ride")}
    assert "Schlüssel" in labels["tourakel"] and "Schlüssel" not in labels["ride"]
    assert "Schlüssel" in purge.purge_user("olaf") and apikeys.list_("olaf") == []


def test_alte_schluessel_gelten_weiter(env, monkeypatch):  # noqa: F811
    """Bis 1.1.2 begannen die Schluessel mit rig_ (nicht riganalyzer_). 1.5.0 lehnte sie faelschlich ab."""
    neu = apikeys.create("olaf", "neu")["key"]
    with monkeypatch.context() as m:
        m.setattr(apikeys, "PREFIX", "rig_")
        alt = apikeys.create("olaf", "alt")["key"]
    assert neu.startswith("tourakel_") and alt.startswith("rig_")
    assert apikeys.user_of(neu, "tourakel") == apikeys.user_of(alt, "tourakel") == "olaf"

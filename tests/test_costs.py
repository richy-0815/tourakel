import json

import pytest

import costs

P = dict(costs.DEFAULTS)


def _fixed_home():
    return (6 + 3) * 730 / 1000 * 0.355 + 3.00


def test_fixed_home():
    r = costs.compute({"a": {"app": "tourakel", "days": ["2026-11-01"]}}, {"a": ["tourakel"]}, P)
    assert r["home"]["fixed"] == pytest.approx(5.33, abs=0.01) and r["home"]["active"] == 1


def test_fixed_s3_and_cloud():
    r = costs.compute({"a": {"app": "tourakel", "days": ["d"]}}, {"a": ["tourakel"]}, P)
    assert r["home_s3"]["fixed"] == pytest.approx(r["home"]["fixed"] + 6.49, abs=0.005)
    assert r["cloud"]["fixed"] == pytest.approx(29.99 + 6.49, abs=0.005)


def test_share_counts_ride_but_lists_only_tourakel():
    users = {"r": {"app": "ride", "days": ["d"]}, "g": {"app": "tourakel", "days": ["d"]}}
    r = costs.compute(users, {"r": ["ride"], "g": ["tourakel"]}, P)["cloud"]
    assert r["active"] == 2 and [a["name"] for a in r["accounts"]] == ["g"]
    assert r["accounts"][0]["share"] == pytest.approx(36.48 / 2, abs=0.01)


def test_profit_abo_and_payg():
    r = costs.compute({"g": {"app": "tourakel", "days": ["d"]}}, {"g": ["tourakel"]}, P)["home"]
    a = r["accounts"][0]
    c = _fixed_home()
    assert costs.fee(4.99, P) == pytest.approx(0.32, abs=0.005)
    assert a["cost"] == pytest.approx(c, abs=0.01)
    assert a["profit_abo"] == pytest.approx(4.99 - costs.fee(4.99, P) - c, abs=0.01)
    assert a["profit_payg"] == pytest.approx(c * 0.30, abs=0.01)
    assert a["price_payg"] == pytest.approx(c * 1.30 + costs.fee(c * 1.30, P), abs=0.01)


def test_fee_zero_amount():
    assert costs.fee(0, P) == 0


def test_overage_split_by_share():
    p = dict(P, s3_egress_incl_gb=1, s3_egress_eur_tb=1000)
    users = {"a": {"app": "tourakel", "days": ["d"], "dl_bytes": 3e9},
             "b": {"app": "tourakel", "days": ["d"], "dl_bytes": 1e9}}
    r = costs.compute(users, {"a": ["tourakel"], "b": ["tourakel"]}, p)
    acc = {x["name"]: x for x in r["cloud"]["accounts"]}
    assert acc["a"]["variable"] == pytest.approx(2.25, abs=0.005)
    assert acc["b"]["variable"] == pytest.approx(0.75, abs=0.005)
    s3 = {x["name"]: x for x in r["home_s3"]["accounts"]}
    assert s3["a"]["variable"] == pytest.approx(2.25, abs=0.005)
    assert all(x["variable"] == 0 for x in r["home"]["accounts"])


def test_storage_overage_uses_days_in_month():
    p = dict(P, s3_incl_gb=0, s3_extra_eur_tb=1000)
    users = {"a": {"app": "tourakel", "days": ["d"], "storage_gbd": 30.0}}
    r = costs.compute(users, {"a": ["tourakel"]}, p, "2026-11")  # 30 Tage -> 1 GB -> 1,00 EUR
    assert r["cloud"]["accounts"][0]["variable"] == pytest.approx(1.0, abs=0.005)


def test_no_activity():
    r = costs.compute({}, {"g": ["tourakel"]}, P)
    for s in r.values():
        assert s["active"] == 0 and s["accounts"][0]["share"] == 0
        assert s["totals"]["break_even"] >= 1


def test_inactive_listed_last_with_zero_share():
    users = {"a": {"app": "tourakel", "days": ["d"], "dl_bytes": 1e9},
             "b": {"app": "tourakel", "days": ["d"]}}
    r = costs.compute(users, {"z": ["tourakel"], "a": ["tourakel"], "b": ["tourakel"]}, dict(P, s3_egress_incl_gb=0))
    names = [a["name"] for a in r["cloud"]["accounts"]]
    assert names == ["a", "b", "z"]
    z = r["cloud"]["accounts"][2]
    assert z["active"] is False and z["share"] == 0 and z["cost"] == 0


def test_upload_hours():
    r = costs.compute({"a": {"app": "tourakel", "days": ["d"], "dl_bytes": 4.5e9}}, {"a": ["tourakel"]}, P)
    assert r["home"]["upload_h"] == pytest.approx(1.0)
    assert r["home_s3"]["upload_h"] == 0 and r["cloud"]["upload_h"] == 0
    r = costs.compute({"a": {"app": "tourakel", "days": ["d"], "build_bytes": 4.5e9}}, {"a": ["tourakel"]}, P)
    assert r["home_s3"]["upload_h"] == pytest.approx(1.0)
    assert r["home"]["upload_h"] == 0 and r["cloud"]["upload_h"] == 0


def test_load_prices_fills_missing(data_dir):
    (data_dir / "costs").mkdir()
    (data_dir / "costs" / "prices.json").write_text(json.dumps({"abo_eur": 5.99}))
    p = costs.load_prices()
    assert p["abo_eur"] == 5.99 and p["marge_pct"] == 30


def test_save_prices_validates(data_dir):
    assert costs.load_prices() == costs.DEFAULTS
    for bad in ({"nope": 1}, {"abo_eur": -1}, {"s3_name": "x" * 81}, {"abo_eur": "x"}):
        with pytest.raises(ValueError):
            costs.save_prices(bad)
    out = costs.save_prices({"abo_eur": 6.0})
    assert out["abo_eur"] == 6.0 and costs.load_prices()["abo_eur"] == 6.0


def test_storage_gb_is_average_occupied_over_snapshot_days():
    users = {"a": {"app": "tourakel", "days": ["d"], "storage_gbd": 4.0, "snaps": 2},
             "b": {"app": "tourakel", "days": ["d"], "storage_gbd": 1.0}}
    acc = {x["name"]: x for x in costs.compute(users, {"a": ["tourakel"], "b": ["tourakel"]}, P, "2026-11")["home"]["accounts"]}
    assert acc["a"]["usage"]["storage_gb"] == pytest.approx(2.0) and acc["b"]["usage"]["storage_gb"] == 0


def test_break_even_none_when_abo_does_not_cover_fee_and_variable():
    r = costs.compute({"a": {"app": "tourakel", "days": ["d"]}}, {"a": ["tourakel"]}, dict(P, abo_eur=0.1))
    assert all(s["totals"]["break_even"] is None for s in r.values())
    r = costs.compute({"a": {"app": "tourakel", "days": ["d"]}}, {"a": ["tourakel"]}, P)
    assert r["home"]["totals"]["break_even"] >= 1


def test_alte_cloud_voreinstellung_wird_ersetzt(data_dir):
    """1.6.4: gespeicherte Tabelle mit dem alten Standard-Server bekommt den neuen, eigene Preise bleiben."""
    import costs
    costs.save_prices({"cloud_name": "Hetzner CAX41 (32 GB)", "cloud_eur": 31.49, "strom_ct": 33.9})
    p = costs.load_prices()
    assert p["cloud_name"] == "Hetzner CX53 (32 GB)" and p["cloud_eur"] == 29.99 and p["strom_ct"] == 35.5
    costs.save_prices({"cloud_name": "Hetzner CAX41 (32 GB)", "cloud_eur": 41.49})
    assert costs.load_prices()["cloud_eur"] == 41.49
    costs.save_prices({"strom_ct": 29.5})
    assert costs.load_prices()["strom_ct"] == 29.5

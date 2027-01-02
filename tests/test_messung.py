"""Zeiten je Planung im Protokoll und der schnelle Streckenvergleich (0.92.3)."""
import math
import random

import pytest

import abbruch
import messung
import planner


def _strecke(seed, n=250):
    rnd, la, lo, out = random.Random(seed), 50.0, 10.0, []
    for _ in range(n):
        la, lo = la + rnd.uniform(-0.01, 0.03), lo + rnd.uniform(-0.02, 0.03)
        out.append((la, lo))
    return out


@pytest.mark.parametrize("seed", range(5))
def test_vergleich_rechnet_wie_punkt_fuer_punkt(seed):
    alt, main = _strecke(seed), _strecke(seed + 100)
    pts, d = planner._abstaende(alt, main)
    ref = planner._thin(planner._dense(main), 800)
    soll = [min(planner._hav(p, q) for q in ref) for p in pts]
    assert d == pytest.approx(soll, abs=1e-6)
    lat, lon, _, weit = planner._via_for(alt, main)
    assert weit == pytest.approx(max(soll), abs=1e-6) and (lat, lon) == pts[soll.index(max(soll))]
    for la, lo, _, x in planner._vias_for(alt, main, 1.0):
        assert x > 1.0 and x == pytest.approx(soll[pts.index((la, lo))], abs=1e-6)


def test_gleiche_strecke_hat_keinen_abstand():
    s = _strecke(1, 40)   # kurz: lange Strecken werden vor dem Vergleich ausgeduennt
    assert planner._via_for(s, s)[3] == pytest.approx(0, abs=1e-6) and planner._vias_for(s, s) == []
    assert not math.isnan(planner._via_for(s[:1] * 2, s)[3])


def test_messung_zaehlt_auch_in_threads():
    texte = []

    def arbeit(_):
        with messung.zeit("route"):
            pass

    with messung.lauf(texte.append):
        with abbruch.Pool(3) as pool:
            list(pool.map(arbeit, range(4)))
        messung.zaehle("gemerkt")
    assert len(texte) == 1 and "gesamt" in texte[0] and "(4x)" in texte[0] and "gemerkt 1" in texte[0]


def test_messung_meldet_auch_nach_fehler_und_schweigt_ohne_lauf():
    texte = []
    with pytest.raises(ValueError), messung.lauf(texte.append), messung.zeit("hoehen"):
        raise ValueError
    assert "hoehen" in texte[0]
    with messung.zeit("route"):
        messung.zaehle("gemerkt")
    assert len(texte) == 1

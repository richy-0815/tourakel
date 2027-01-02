"""Kraftstoffsorten der Preisabfrage (seit 1.3.0): Diesel, Super E5 und Super E10 – gemeinsam fuer alle Quellen (fuelprice*.py).

Eine Station der Gesamtlisten (FR/ES/IT/DK) traegt alle Sorten:
{"lat", "lon", "name", "flags", "fuel": {Sorte: {"price", "at", "product"}}, "out": [ausverkaufte Sorten]}.
product steht nur da, wenn die gefundene Sorte von der gewuenschten abweicht oder unsicher ist (z. B. „SP98“ statt SP95).
"""

KINDS = ("diesel", "e5", "e10")
MAYBE_E10 = "Super 95, kann E10 sein"   # Quelle nennt nur „95 Oktan“ – fuer E5-Fahrer muss das dabeistehen


def offer(price, at=None, product=None):
    """Preis einer Sorte an einer Station oder None ohne Preis."""
    return None if price is None else {"price": price, "at": at, "product": product}


def fuels(**kinds):
    """{Sorte: Angebot} ohne die Sorten, die es nicht gibt."""
    return {k: v for k, v in kinds.items() if v}


def sells(station, kind):
    return kind in station["fuel"] or kind in station.get("out", ())


def hit(kind, price, product=None, **rest):
    """Antwort je Tankstelle. „diesel“ bleibt fuer Aufrufer ohne Sorte (Navi-Apps) erhalten."""
    out = {"price": price, "kind": kind, **rest}
    if kind == "diesel":
        out["diesel"] = price
    if product:
        out["product"] = product
    return out

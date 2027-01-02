"""Wo bleibt die Zeit beim Planen? (0.92.3) Der Endpunkt oeffnet mit lauf() eine Messung, die Teilarbeiten melden sich mit
zeit("route") oder zaehle("gemerkt"); am Ende steht eine Zeile im Protokoll. Die Messung liegt wie in abbruch.py in einer
Kontextvariable: asyncio.to_thread und abbruch.Pool nehmen sie mit. Ohne lauf() (Navi-App, Paketbau, Tests) passiert nichts.
Teilarbeiten laufen teils gleichzeitig – ihre Summen koennen deshalb laenger sein als die ganze Planung."""

import contextvars
import threading
import time
from contextlib import contextmanager

_lauf = contextvars.ContextVar("messung", default=None)


class Lauf:
    def __init__(self):
        self._lock = threading.Lock()
        self._t0 = time.monotonic()
        self._cpu0 = time.process_time()
        self._teile = {}    # Name -> [Sekunden, Anzahl]
        self._zahlen = {}

    def dazu(self, name, sek):
        with self._lock:
            t = self._teile.setdefault(name, [0.0, 0])
            t[0] += sek
            t[1] += 1

    def zaehle(self, name):
        with self._lock:
            self._zahlen[name] = self._zahlen.get(name, 0) + 1

    def text(self):
        """„gesamt 12.3 s, Rechenzeit 4.0 s; route 8.1 s (37x), hoehen 2.0 s (4x); gemerkt 1“ – Rechenzeit ist die des
        ganzen Prozesses, also auch von allem, was daneben laeuft."""
        with self._lock:
            out = [f"gesamt {time.monotonic() - self._t0:.1f} s, Rechenzeit {time.process_time() - self._cpu0:.1f} s"]
            if self._teile:
                out.append(", ".join(f"{k} {s:.1f} s ({n}x)" for k, (s, n) in sorted(self._teile.items())))
            if self._zahlen:
                out.append(", ".join(f"{k} {n}" for k, n in sorted(self._zahlen.items())))
        return "; ".join(out)


@contextmanager
def lauf(melden):
    """Messung fuer alles, was im Block laeuft; danach melden(text) – auch nach Fehler oder Abbruch."""
    m = Lauf()
    token = _lauf.set(m)
    try:
        yield m
    finally:
        _lauf.reset(token)
        melden(m.text())


@contextmanager
def zeit(name):
    m = _lauf.get()
    if m is None:
        yield
        return
    t0 = time.monotonic()
    try:
        yield
    finally:
        m.dazu(name, time.monotonic() - t0)


def zaehle(name):
    m = _lauf.get()
    if m is not None:
        m.zaehle(name)

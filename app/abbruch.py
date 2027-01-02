"""Abbrechbare Rechnungen (0.91.1): Geht der Browser weg (Abbrechen, neue Planung, Seite zu), soll auch der Server
aufhoeren. Bis 0.91.0 rechnete die Routenplanung im Hintergrund zu Ende – abbrechen und neu starten stapelte Arbeit.

Der Endpunkt startet die Rechnung mit ausfuehren(); sie fragt vor jeder teuren Teilarbeit pruefen(). Das Zeichen liegt in
einer Kontextvariable: asyncio.to_thread nimmt sie mit, fuer eigene Threads gibt es Pool. Ohne ausfuehren() (Navi-App,
Paketbau, Tourenkatalog, Tests) wird nie abgebrochen."""

import asyncio
import contextvars
import threading
from concurrent.futures import ThreadPoolExecutor

from fastapi import HTTPException

_stop = contextvars.ContextVar("abbruch", default=None)


class Abgebrochen(Exception):
    """Niemand wartet mehr auf das Ergebnis."""


def pruefen():
    stop = _stop.get()
    if stop is not None and stop.is_set():
        raise Abgebrochen


class Pool(ThreadPoolExecutor):
    """ThreadPoolExecutor, dessen Aufgaben das Abbruch-Zeichen des Aufrufers sehen (map geht ueber submit)."""

    def submit(self, fn, /, *args, **kwargs):
        return super().submit(contextvars.copy_context().run, fn, *args, **kwargs)


async def ausfuehren(request, fn, *args):
    """fn(*args) im Thread; trennt der Browser die Verbindung, endet sie beim naechsten pruefen()."""
    stop = threading.Event()

    async def wache():
        # request.is_disconnected() merkt hinter app.middleware("http") nichts – daher auf die Meldung selbst warten
        # (der Anfragetext ist schon gelesen, es kommt nur noch das Trennen)
        while (await request.receive())["type"] != "http.disconnect":
            pass
        stop.set()

    token = _stop.set(stop)
    waechter = asyncio.create_task(wache())
    try:
        return await asyncio.to_thread(fn, *args)
    except Abgebrochen:
        raise HTTPException(499, "Abgebrochen.") from None   # liest niemand mehr, steht nur im Protokoll
    finally:
        stop.set()   # wird die Anfrage selbst abgebrochen, laeuft der Thread sonst weiter
        waechter.cancel()
        _stop.reset(token)

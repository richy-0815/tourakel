"""Speicher-Quota je Konto (seit 0.99.0, nur Tourakel): Platz und Zahl der Touren.

Standard fuer alle, Abweichung je Login in users.json: {"quota": {"mb": 2000, "trips": 300}} (fehlt ein Wert, gilt der
Standard). Alles zaehlt zusammen: Touren, Analysen, fruehere Staende (trips.py) und Navi-Pakete (package.py)."""

import admin
import auth

MB = 50         # 1 MB = 1.000.000 Byte; reicht locker fuer Touren. Navi-Pakete (je 0,3–4 GB) nur nach Freischaltung
TRIPS = 15      # Touren je Login
RANGE = {"mb": (10, 20000, "Speicherplatz", "MB"), "trips": (1, 1000, "Touren", "Stück")}


def own(user):
    """Abweichung vom Standard ({} = keine)."""
    return dict((auth.users().get((user or "").strip().lower()) or {}).get("quota") or {})


def limits(user):
    return {"mb": MB, "trips": TRIPS, **own(user)}


def packages(user):
    """Navi-Pakete freigeschaltet? Ja, sobald der Oberadmin mehr Speicherplatz als den Standard gegeben hat."""
    return limits(user)["mb"] > MB


def _value(key, v):
    lo, hi, name, unit = RANGE[key]
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise admin.AdminError(f"{name}: ganze Zahl von {lo} bis {hi} {unit}, leer = Standard.")
    return v


def set_(name, values, scope="all", app=None):
    """Beide Werte setzen (None = Standard) -> Abweichung. Nur der Oberadmin."""
    if scope != "all":
        raise admin.Forbidden("Den Speicherplatz ändert nur der Oberadmin.")
    if not isinstance(values, dict) or set(values) != set(RANGE):
        raise admin.AdminError("Speicherplatz und Touren angeben (leer = Standard).")
    new = {k: v for k in RANGE if (v := _value(k, values[k])) is not None}
    with auth.WRITE_LOCK:
        data = auth.read_disk()
        u = dict(admin._target(data, name, scope, app))
        u.pop("quota", None)
        if new:
            u["quota"] = new
        auth.save_users({**data, name: u})
    return new

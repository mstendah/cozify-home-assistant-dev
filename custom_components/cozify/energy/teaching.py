"""Teaching shared between the learnings of one home on one Home Assistant.

What the user taught (named signatures, guesses marked wrong, "not the same appliance" answers, rejected names)
is the same fact in every Cozify entry that reads the same home: the production Cozify HAN, a development copy,
a second integration domain. Each learning keeps its own database; this module keeps one small database per
home beside them and brings them to the same teaching. Never shared: cycles, times, usage, hints and the fit
of a meter's devices, which belong to one meter.

A home is the meter's own identity: a Cozify HAN's uuid, a hub's id with the meter's device id. Two homes on
one Home Assistant never meet.
"""
from __future__ import annotations

import logging
import re
import sqlite3
import time
from pathlib import Path

from ..const import KIND, KIND_HAN, KIND_HUB
from .nilm.store import SAME_MODE_TOL, Store, signature_id

_LOGGER = logging.getLogger(__name__)
SIGNAL = "cozify_teaching_changed"          # one name for every domain: the same file is read by all of them


def home_key(learning) -> str | None:
    """The home a learning belongs to, or None when it has no identity that other entries can share."""
    host = getattr(learning, "host", None)
    uid = getattr(host, "unique_id", None)
    if host is None or not uid:
        return None
    kind = host.data.get(KIND)
    if kind == KIND_HAN:
        return str(uid)
    if kind == KIND_HUB and getattr(learning, "device_id", None):
        return f"{uid}_{learning.device_id}"
    return None


def shared_path(hass, key: str) -> str:
    return hass.config.path(f".storage/cozify_teaching_{re.sub(r'[^a-z0-9]+', '_', key.lower()).strip('_')}.db")


def sync(local: Store, shared: Store) -> tuple[bool, bool]:
    """Bring a learning and the shared teaching to the same state. Returns (local changed, shared changed).

    A rename, a removal and a new group are passed on as such, in order (a signature only ever added would bring
    the old name back). Rejected names are compared with what the learning had at its last sync, so a name taken
    back in one entry is taken back in the others too. The signatures themselves only add (Store.teaching_apply)."""
    local_changed = shared_changed = False
    # Renames, removals and new groups first, in the order they were made: what the others did since this
    # learning last looked, then what this learning did.
    for _seq, op, a, b in shared.teaching_ops(local.teaching_seq()):
        if op == "rename" and b:
            local.rename_label(a, b)
        elif op == "forget":
            local.forget_label(a)
        local.teaching_do(op, a, b)
        local_changed = True
    for op, a, b in local.teaching_pending():
        shared.teaching_do(op, a, b)
        shared.teaching_log(op, a, b)
        shared_changed = True
    ops = shared.teaching_ops()
    local.teaching_passed_on(ops[-1][0] if ops else 0)
    mine, last, theirs = local.rejected(), local.synced_rejected(), shared.rejected()
    merged = (theirs | (mine - last)) - (last - mine)
    local_changed |= merged != mine
    shared_changed |= merged != theirs
    if merged != theirs:
        shared.set_rejected(merged)
    if merged != mine:
        local.set_rejected(merged)
    if merged != last:
        local.set_synced_rejected(merged)
    shared_changed |= shared.teaching_apply(local.teaching_export())
    local_changed |= local.teaching_apply(shared.teaching_export())
    return local_changed, shared_changed


_TABLES = {"personal": "SELECT * FROM personal", "wrong": "SELECT sig_id, bucket FROM wrong",
           "not_same": "SELECT device, appliance FROM not_same", "rejected": "SELECT name FROM rejected"}


def read_database(path: str) -> dict:
    """The teaching in another learning's database, read only (the file may belong to a running integration and
    may be older than this schema: a table or column that is not there is simply empty)."""
    out: dict = {"personal": [], "wrong": [], "not_same": [], "rejected": []}
    if not Path(path).exists():
        return out
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    try:
        db.row_factory = sqlite3.Row
        for key, sql in _TABLES.items():
            try:
                rows = db.execute(sql).fetchall()
            except sqlite3.Error:
                continue
            out[key] = [dict(r) for r in rows] if key == "personal" else \
                [r[0] for r in rows] if key == "rejected" else [list(r) for r in rows]
    finally:
        db.close()
    return out


def adopt(shared: Store, data: dict) -> bool:
    """Add another learning's teaching to the shared one (names rejected there are rejected here too)."""
    changed = shared.teaching_apply(data)
    names = shared.rejected()
    new = set(data.get("rejected") or []) - names
    if new:
        shared.set_rejected(names | new)
        changed = True
    return changed


PRODUCTION_HAN = "cozify_" + "han"       # the production Cozify HAN integration, whatever this copy moves from


def production_databases(hass, key: str) -> list[str]:
    """The appliance databases of the production Cozify HAN entries that read this home."""
    return [hass.config.path(f".storage/{PRODUCTION_HAN}_appliances_{e.entry_id}.db")
            for e in hass.config_entries.async_entries(PRODUCTION_HAN) if e.unique_id == key]


def write_database(path: str, data: dict) -> dict:
    """Add teaching to the production integration's own database, after a backup copy beside it.

    Only adds: a signature of a power level the database does not know, or one taught more often than its own;
    wrong guesses and rejected names when the tables are there. Nothing is deleted or renamed, and columns the
    older schema lacks are left out. The integration reads its signatures when it starts or reloads, so this
    reaches it then. Returns what was added."""
    done = {"backup": None, "personal": 0, "other": 0}
    if not Path(path).exists():
        return done
    db = sqlite3.connect(path, timeout=10)
    try:
        db.row_factory = sqlite3.Row
        backup = f"{path}.before-teaching-{int(time.time())}"
        copy = sqlite3.connect(backup)
        try:
            db.backup(copy)
        finally:
            copy.close()
        done["backup"] = backup
        have = {r["name"] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "personal" in have:
            cols = {r["name"] for r in db.execute("PRAGMA table_info(personal)")}
            for row in data.get("personal") or []:
                name, phases, power = row.get("name"), row.get("phases"), row.get("power_w")
                if not name or phases is None or not power:
                    continue
                best, best_rel = None, None
                for r in db.execute("SELECT * FROM personal WHERE name=? AND phases=?", (name, phases)):
                    rel = abs(power - r["power_w"]) / max(r["power_w"], 1.0)
                    if rel <= SAME_MODE_TOL and (best_rel is None or rel < best_rel):
                        best, best_rel = r, rel
                values = {c: row.get(c) for c in Store.PERSONAL_COLS if c in cols}
                values["n"] = int(row.get("n") or 1)
                values["category"] = row.get("category") or "other"
                if best is None:
                    base, new_id, k = row.get("id") or signature_id(name), None, 2
                    new_id = base
                    while db.execute("SELECT 1 FROM personal WHERE id=?", (new_id,)).fetchone():
                        new_id, k = f"{base}_{k}", k + 1
                    db.execute(f"INSERT INTO personal(id,{','.join(values)}) VALUES (?{',?' * len(values)})",
                               (new_id, *values.values()))
                    done["personal"] += 1
                elif values["n"] > best["n"]:
                    sets = {c: v for c, v in values.items() if c not in ("name", "phases")}
                    db.execute(f"UPDATE personal SET {','.join(c + '=?' for c in sets)} WHERE id=?",
                               (*sets.values(), best["id"]))
                    done["personal"] += 1
        for table, key, cols in (("wrong", "wrong", 2), ("not_same", "not_same", 2)):
            if table in have:
                for row in data.get(key) or []:
                    done["other"] += db.execute(f"INSERT OR IGNORE INTO {table} VALUES (?,?)", tuple(row[:cols])).rowcount
        if "rejected" in have:
            for name in data.get("rejected") or []:
                done["other"] += db.execute("INSERT OR IGNORE INTO rejected VALUES (?)", (name,)).rowcount
        db.commit()
    finally:
        db.close()
    return done


def survey(storage: str) -> list[dict]:
    """Every appliance database in Home Assistant's storage folder, whichever Cozify integration or copy made it
    (also ones left behind by an integration that is gone): its size, when it was last written and how much
    teaching it holds. Read only."""
    out = []
    for path in sorted(Path(storage).glob("*appliances*.db")) + sorted(Path(storage).glob("cozify_teaching_*.db")):
        row: dict = {"database": path.name, "bytes": path.stat().st_size,
                     "changed": time.strftime("%Y-%m-%d %H:%M", time.localtime(path.stat().st_mtime))}
        try:
            db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
            try:
                for key, sql in (("signatures", "SELECT COUNT(*) FROM personal"),
                                 ("names", "SELECT COUNT(DISTINCT name) FROM personal"),
                                 ("events", "SELECT COUNT(*) FROM cycles"),
                                 ("events_named_by_user", "SELECT COUNT(*) FROM cycles WHERE label_src='user'")):
                    try:
                        row[key] = db.execute(sql).fetchone()[0]
                    except sqlite3.Error as err:
                        row[key] = f"not readable: {err}"
            finally:
                db.close()
        except sqlite3.Error as err:
            row["error"] = str(err)
        out.append(row)
    return out

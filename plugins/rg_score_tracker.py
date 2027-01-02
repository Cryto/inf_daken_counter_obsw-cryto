"""rg-score-tracker plugin: sends your plays to your rg-score-tracker IIDX scores.

Setup: copy rg_score_tracker.example.json to rg_score_tracker.json (same
folder), fill in your site's Supabase URL, anon key and your site login, then
turn plugins on in Tool > Plugins and restart.

Every play is sent to the site right after daken saves it (a few seconds after the
play, once the result screen has completed it). When daken starts it
also sends any plays saved while it was closed or the plugin was off (the first
time: the best of each chart from the whole play log). In Tool > Plugins,
"Sync scores now" does the same catch-up by hand, for example after a send
failed. The site keeps the best of each field, so a worse play never lowers a
score, and every play also lands in the chart's score history.

Daken has no song ID, so charts are matched by title + play style + difficulty
(the note count settles songs that share a title). Plays that match no chart
are listed in rg_score_tracker.unmatched.txt. Skipped: plays with no lamp,
battle plays, and EX scores above the chart's maximum (a misread would stick).

Standard library only: a plugin can only import what the app bundles.
"""

import json
import sqlite3
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

PLUGIN_NAME = "rg-score-tracker sync"
PLUGIN_DESCRIPTION = "Sends each play to your rg-score-tracker IIDX scores after it is saved (needs rg_score_tracker.json)."

# Daken's enum values (src/classes.py).
LAMPS = [None, "FAILED", "ASSIST_CLEAR", "EASY_CLEAR", "CLEAR", "HARD_CLEAR", "EX_HARD_CLEAR", "FULL_COMBO"]
STYLES = ["SP", "DP"]
DIFFICULTIES = ["B", "N", "H", "A", "L"]
PAGE = 1000
DETECT_PLAY = 1  # daken's detect_mode for a row stored from the play screen (a result-screen row may replace it)
PLAY_ROW_WAIT = 45.0  # seconds to wait for the result screen to finish a play row before sending it as it is


def normalize_title(title: str) -> str:
    text = unicodedata.normalize("NFKC", title)
    for wave in "〜⁓∼":
        text = text.replace(wave, "~")
    for dash in "‐‑‒–—―−":
        text = text.replace(dash, "-")
    return " ".join(text.split()).lower()


def build_lookup(charts):
    lookup = {}
    for chart in charts:
        song = chart.get("songs") or {}
        seen = set()
        for title in (song.get("title"), song.get("title_english")):
            if not title:
                continue
            key = (normalize_title(title), chart["play_style"], chart["difficulty"])
            if key in seen:
                continue
            seen.add(key)
            lookup.setdefault(key, []).append(chart)
    return lookup


def match_play(play, lookup):
    """('score', row) | ('skipped', reason) | ('unmatched', reason)."""
    lamp_index = play.get("lamp")
    lamp = LAMPS[lamp_index] if isinstance(lamp_index, int) and 0 <= lamp_index < len(LAMPS) else None
    if not lamp:
        return "skipped", "no lamp"
    if play.get("option_battle"):
        return "skipped", "battle play"
    title, style, diff = play.get("title"), play.get("play_style"), play.get("difficulty")
    if not title or style is None or diff is None:
        return "skipped", "incomplete row"
    if not (0 <= style < len(STYLES) and 0 <= diff < len(DIFFICULTIES)):
        return "skipped", "unknown style or difficulty"
    candidates = lookup.get((normalize_title(title), STYLES[style], DIFFICULTIES[diff]), [])
    if len(candidates) == 1:
        chart = candidates[0]
    elif len(candidates) > 1:
        notes = play.get("notes")
        by_notes = [c for c in candidates if notes and c.get("note_count") == notes]
        if len(by_notes) != 1:
            return "unmatched", f"ambiguous title ({len(candidates)} songs)"
        chart = by_notes[0]
    else:
        return "unmatched", "no catalog chart"
    # An EX score can't exceed twice the note count; a bigger one is a misread.
    max_ex = (chart.get("note_count") or play.get("notes") or 0) * 2
    score = play.get("score")
    if score is not None and max_ex > 0 and score > max_ex:
        return "skipped", f"EX {score} above the chart's maximum {max_ex}"
    bp = play.get("bp")
    return "score", {
        "chart_id": chart["id"],
        "ex_score": score,
        "clear_lamp": lamp,
        "miss_count": bp if bp is not None and bp >= 0 else None,
    }


def best_per_chart(rows):
    best = {}
    for row in rows:
        prev = best.get(row["chart_id"])
        if prev is None:
            best[row["chart_id"]] = dict(row)
            continue
        if row["ex_score"] is not None and (prev["ex_score"] is None or row["ex_score"] > prev["ex_score"]):
            prev["ex_score"] = row["ex_score"]
        if LAMPS.index(row["clear_lamp"]) > LAMPS.index(prev["clear_lamp"]):
            prev["clear_lamp"] = row["clear_lamp"]
        if row["miss_count"] is not None and (prev["miss_count"] is None or row["miss_count"] < prev["miss_count"]):
            prev["miss_count"] = row["miss_count"]
    return list(best.values())


class Supabase:
    """The little of Supabase's REST API this needs, over urllib."""

    def __init__(self, url, anon_key, email, password, timeout=30):
        self.url = url.rstrip("/")
        self.anon_key = anon_key
        self.email = email
        self.password = password
        self.timeout = timeout
        self.token = None

    def _request(self, method, path, body=None, headers=None, auth=True):
        req_headers = {"apikey": self.anon_key, "Content-Type": "application/json", **(headers or {})}
        if auth and self.token:
            req_headers["Authorization"] = f"Bearer {self.token}"
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.url + path, data=data, method=method, headers=req_headers)
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            raw = resp.read()
        return json.loads(raw) if raw else None

    def login(self):
        data = self._request(
            "POST", "/auth/v1/token?grant_type=password",
            {"email": self.email, "password": self.password}, auth=False,
        )
        self.token = data["access_token"]

    def request(self, method, path, body=None, headers=None):
        """Like _request, signing in first and once more if the token was refused."""
        if self.token is None:
            self.login()
        try:
            return self._request(method, path, body, headers)
        except urllib.error.HTTPError as err:
            if err.code not in (401, 403):
                raise
            self.login()
            return self._request(method, path, body, headers)

    def load_charts(self):
        charts, last = [], 0
        select = urllib.parse.quote("id,song_id,play_style,difficulty,note_count,songs(title,title_english)", safe=",()")
        while True:
            page = self.request("GET", f"/rest/v1/charts?select={select}&id=gt.{last}&order=id.asc&limit={PAGE}")
            charts.extend(page)
            if len(page) < PAGE:
                return charts
            last = page[-1]["id"]

    def upsert_scores(self, rows):
        for i in range(0, len(rows), 500):
            chunk = rows[i:i + 500]
            done = self.request(
                "POST", "/rest/v1/scores?on_conflict=chart_id", chunk,
                {"Prefer": "resolution=merge-duplicates,return=representation"},
            )
            # Row-level security turns a refused write into a silent no-op.
            if len(done or []) < len(chunk):
                raise RuntimeError(f"only {len(done or [])} of {len(chunk)} score(s) were accepted (is the login the site owner's?)")


class Sync:
    def __init__(self, api, settings):
        self.api = api
        self.log = api.logger
        self.dir = api.plugin_dir
        self.state_path = self.dir / "rg_score_tracker.state.json"
        self.unmatched_path = self.dir / "rg_score_tracker.unmatched.txt"
        self.client = Supabase(settings["supabase_url"], settings["anon_key"], settings["email"], settings["password"])
        self.lookup = {}
        self.lookup_loaded_at = 0.0
        self.reported = set()
        self.lock = threading.Lock()
        self.caught_up = False  # True once everything saved earlier has been sent
        self.pending = {}  # row id -> timer, for play-screen rows waiting for their result screen
        
    # -- state ---------------------------------------------------------------

    def _load_state(self):
        try:
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        except Exception:
            return None

    def _save_state(self, last_id, db):
        self.state_path.write_text(json.dumps({"db": db, "lastId": last_id}), encoding="utf-8")

    # -- catalog -------------------------------------------------------------

    def _catalog(self, force=False):
        if force or not self.lookup or time.time() - self.lookup_loaded_at > 6 * 3600:
            self.lookup = build_lookup(self.client.load_charts())
            self.lookup_loaded_at = time.time()
            self.log.info(f"rg-score-tracker catalog loaded ({sum(len(v) for v in self.lookup.values())} entries)")
        return self.lookup

    def _classify(self, plays):
        lookup = self._catalog()
        results = [(p, *match_play(p, lookup)) for p in plays]
        if any(kind == "unmatched" for _, kind, _ in results) and time.time() - self.lookup_loaded_at > 300:
            lookup = self._catalog(force=True)  # new songs may have been added to the catalog
            results = [(p, *match_play(p, lookup)) for p in plays]
        for play, kind, detail in results:
            if kind == "unmatched":
                key = (play.get("title"), detail)
                if key not in self.reported:
                    self.reported.add(key)
                    with open(self.unmatched_path, "a", encoding="utf-8") as f:
                        f.write(f"{play.get('title')}\t{detail}\n")
        return results

    # -- entry points --------------------------------------------------------

    def sync_now(self):
        """Sends the plays saved since the last sync. Returns a message for the user.

        The first sync sends the best of each chart from the whole play log;
        later ones send each new play on its own, in order.
        """
        with self.lock:
            db = str(self.api.database_path)
            state = self._load_state()
            first = state is None or state.get("db") != db
            plays = self._read_plays(0 if first else state["lastId"], db)
            if not plays:
                self.caught_up = True
                return "Nothing new since the last sync."
            results = self._classify(plays)
            rows = [r for _, kind, r in results if kind == "score"]
            unmatched = sum(1 for _, kind, _ in results if kind == "unmatched")
            if first:
                rows = best_per_chart(rows)
                self.client.upsert_scores(rows)
            else:
                for row in rows:
                    self.client.upsert_scores([row])
            self._save_state(plays[-1]["id"], db)  # only after everything was sent
            self.caught_up = True
            message = f"Sent {len(rows)} score(s) from {len(plays)} play(s)" + (" (first sync: best of each chart)." if first else ".")
            if unmatched:
                message += f" {unmatched} play(s) matched no chart (see {self.unmatched_path.name})."
            self.log.info(f"rg-score-tracker: {message}")
            return message

    def on_start(self, _payload):
        """Catch up on plays saved while daken was closed or the plugin was off."""
        try:
            self.sync_now()
        except Exception:
            self.log.exception("rg-score-tracker start-up sync failed (press Sync scores now to retry)")

    def on_result(self, play):
        """Called when daken stores a play row or finishes it from the result screen.

        A row made on the play screen is completed a few seconds later by the result screen
        (for example the clear lamp). Wait for that, so one play is sent once with its final
        values; if the result screen never arrives, send the play row as it is after a while.
        """
        row_id = play.get("id")
        if play.get("detect_mode") == DETECT_PLAY:
            with self.lock:
                self._cancel_pending(row_id)
                timer = threading.Timer(PLAY_ROW_WAIT, self._send_pending, args=(row_id,))
                timer.daemon = True
                self.pending[row_id] = timer
                timer.start()
            return
        with self.lock:
            self._cancel_pending(row_id)
            self._send_live(play)

    def _cancel_pending(self, row_id):
        timer = self.pending.pop(row_id, None)
        if timer is not None:
            timer.cancel()

    def _send_pending(self, row_id):
        """The result screen did not complete this play row in time: send it as stored."""
        with self.lock:
            if self.pending.pop(row_id, None) is None:
                return
            try:
                plays = self._read_plays(row_id - 1, str(self.api.database_path))
            except Exception:
                self.caught_up = False
                self.log.exception("rg-score-tracker could not read a play (press Sync scores now to retry)")
                return
            if plays and plays[0]["id"] == row_id:
                self._send_live(plays[0])

    def on_exit(self, _payload):
        """Send plays still waiting for their result screen before daken closes."""
        for row_id in list(self.pending):
            self._send_pending_now(row_id)

    def _send_pending_now(self, row_id):
        timer = self.pending.get(row_id)
        if timer is not None:
            timer.cancel()
            self._send_pending(row_id)

    def _send_live(self, play):
        """Sends one play. The caller holds self.lock."""
        try:
            (_, kind, detail), = self._classify([play])
            if kind == "score":
                self.client.upsert_scores([detail])
                self.log.info(f"rg-score-tracker: sent {play.get('title')}")
            # Move the saved position forward only while nothing earlier is waiting to be
            # sent, or the next catch-up would skip those plays.
            db = str(self.api.database_path)
            state = self._load_state()
            if self.caught_up and not self.pending and (state is None or state.get("db") == db):
                self._save_state(play["id"], db)
        except Exception:
            self.caught_up = False  # keep the position; the catch-up resends from there
            self.log.exception("rg-score-tracker could not send a play (press Sync scores now, or restart daken, to retry)")

    def _read_plays(self, after_id, db):
        con = sqlite3.connect(f"file:{Path(db).resolve().as_posix()}?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        try:
            columns = {r["name"] for r in con.execute("PRAGMA table_info(results)")}
            wanted = [c for c in ("id", "title", "play_style", "difficulty", "lamp", "score", "bp", "notes", "timestamp", "option_battle", "detect_mode") if c in columns]
            return [dict(r) for r in con.execute(f"SELECT {', '.join(wanted)} FROM results WHERE id > ? ORDER BY id", (after_id,))]
        finally:
            con.close()


def register(api):
    settings_path = api.plugin_dir / "rg_score_tracker.json"
    try:
        settings = json.loads(settings_path.read_text(encoding="utf-8"))
        missing = [k for k in ("supabase_url", "anon_key", "email", "password") if not str(settings.get(k, "")).strip()]
        if missing:
            raise ValueError(f"missing {', '.join(missing)}")
    except FileNotFoundError:
        raise RuntimeError(f"copy rg_score_tracker.example.json to {settings_path.name} and fill it in")
    sync = Sync(api, {k: str(settings[k]).strip() for k in ("supabase_url", "anon_key", "email", "password")})
    api.subscribe("app_start", sync.on_start)
    api.subscribe("result_saved", sync.on_result)
    api.subscribe("app_exit", sync.on_exit)
    api.add_action("Sync scores now", sync.sync_now)

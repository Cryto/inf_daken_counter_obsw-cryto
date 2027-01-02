"""Tests for the plugin loader and the rg-score-tracker plugin (stdlib unittest).

Run from the repo root:  python -m unittest discover -s tests
"""

import json
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.plugins import PluginManager  # noqa: E402


def wait_for(predicate, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if predicate():
            return True
        time.sleep(0.02)
    return False


class PluginManagerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        (self.dir / "good.py").write_text(
            "PLUGIN_NAME='Good'\nPLUGIN_DESCRIPTION='d'\nseen=[]\n"
            "def register(api):\n"
            "    api.subscribe('result_saved', lambda p: seen.append(p['title']))\n"
            "    api.subscribe('app_exit', lambda p: seen.append('exit'))\n"
        )
        (self.dir / "broken.py").write_text("raise RuntimeError('boom at import')\n")
        (self.dir / "noregister.py").write_text("x = 1\n")
        (self.dir / "raises.py").write_text(
            "def register(api):\n    api.subscribe('result_saved', lambda p: 1/0)\n"
        )
        pkg = self.dir / "pkgplugin"
        pkg.mkdir()
        (pkg / "__init__.py").write_text("def register(api):\n    pass\n")
        (self.dir / "_private.py").write_text("raise SystemExit\n")
        (self.dir / "notes.txt").write_text("not a plugin")

    def tearDown(self):
        self.tmp.cleanup()

    def test_discover_runs_no_plugin_code(self):
        manager = PluginManager(self.dir)
        names = [i.plugin_id for i in manager.discover()]
        self.assertEqual(names, ["broken", "good", "noregister", "pkgplugin", "raises"])
        self.assertFalse(any(i.loaded for i in manager.plugins.values()))

    def test_load_isolates_failures_and_delivers_events(self):
        manager = PluginManager(self.dir)
        manager.load_all()
        p = manager.plugins
        self.assertTrue(p["good"].loaded)
        self.assertEqual(p["good"].name, "Good")
        self.assertIn("boom at import", p["broken"].error)
        self.assertIn("register", p["noregister"].error)
        self.assertTrue(p["pkgplugin"].loaded)
        manager.emit("result_saved", {"title": "Estella"})  # 'raises' fails, 'good' still gets it
        manager.emit("result_saved", {"title": "INORI"})
        manager.shutdown()
        self.assertEqual(sys.modules["daken_plugin_good"].seen, ["Estella", "INORI", "exit"])

    def test_disabled_plugins_are_not_imported(self):
        manager = PluginManager(self.dir)
        manager.load_all(disabled={"good", "broken", "noregister", "raises", "pkgplugin"})
        self.assertFalse(any(i.loaded or i.error for i in manager.plugins.values()))
        manager.shutdown()

    def test_emit_before_load_is_ignored(self):
        PluginManager(self.dir).emit("result_saved", {"title": "x"})  # must not raise or queue

    def test_actions_run_on_demand_and_report_success_or_failure(self):
        (self.dir / "act.py").write_text(
            "calls = []\n"
            "def register(api):\n"
            "    api.add_action('Do it', lambda: calls.append(1) or 'done')\n"
            "    api.add_action('Break', lambda: 1 / 0)\n")
        manager = PluginManager(self.dir)
        manager.load_all()
        self.assertEqual(set(manager.plugins["act"].actions), {"Do it", "Break"})
        got = []
        done = threading.Event()
        manager.run_action("act", "Do it", lambda m, ok: (got.append((m, ok)), done.set()))
        self.assertTrue(done.wait(5))
        self.assertEqual(got, [("done", True)])
        done.clear()
        manager.run_action("act", "Break", lambda m, ok: (got.append((m, ok)), done.set()))
        self.assertTrue(done.wait(5))
        self.assertEqual(got[1][1], False)
        self.assertIn("ZeroDivisionError", got[1][0])
        manager.shutdown()

    def test_unknown_event_is_rejected(self):
        (self.dir / "badevent.py").write_text("def register(api):\n    api.subscribe('nope', print)\n")
        manager = PluginManager(self.dir)
        manager.load_all()
        self.assertIn("unknown event", manager.plugins["badevent"].error)
        manager.shutdown()


class StubSupabase(BaseHTTPRequestHandler):
    charts = []
    scores = {}
    logins = 0
    reject_first_write = False
    fail_writes = False

    def log_message(self, *a):
        pass

    def _send(self, code, body):
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        url = urlparse(self.path)
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length) or b"null")
        if url.path == "/auth/v1/token":
            type(self).logins += 1
            return self._send(200, {"access_token": f"tok{type(self).logins}"})
        if url.path == "/rest/v1/scores":
            if self.headers.get("Authorization") != f"Bearer tok{type(self).logins}":
                return self._send(401, {})
            if type(self).reject_first_write:
                type(self).reject_first_write = False
                return self._send(401, {})
            if type(self).fail_writes:
                return self._send(500, {})
            for row in body:
                type(self).scores.setdefault(row["chart_id"], []).append(row)
            return self._send(201, body)
        self._send(404, {})

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/rest/v1/charts":
            q = parse_qs(url.query)
            after = int(q["id"][0].removeprefix("gt."))
            limit = int(q["limit"][0])
            rows = [c for c in type(self).charts if c["id"] > after][:limit]
            return self._send(200, rows)
        self._send(404, {})


def chart(cid, style, diff, title, notes, english=None):
    return {"id": cid, "song_id": cid, "play_style": style, "difficulty": diff, "note_count": notes,
            "songs": {"title": title, "title_english": english}}


class RgScoreTrackerPluginTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        # 2,300 filler charts so the catalog needs three pages.
        filler = [chart(1000 + i, "SP", "H", f"Filler {i}", 500) for i in range(2300)]
        StubSupabase.charts = [
            chart(1, "SP", "A", "Estella", 1000),
            chart(2, "SP", "H", "JET WORLD", 800),
            chart(3, "SP", "A", "SHOOTING STAR", 800),
            chart(4, "SP", "A", "Shooting Star", 1200),
            chart(5, "DP", "L", "A MINSTREL ～ ver. short-scape ～", 2000),
        ] + filler
        StubSupabase.scores = {}
        StubSupabase.logins = 0
        StubSupabase.reject_first_write = False
        StubSupabase.fail_writes = False
        self.server = HTTPServer(("127.0.0.1", 0), StubSupabase)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        (self.dir / "rg_score_tracker.json").write_text(json.dumps({
            "supabase_url": f"http://127.0.0.1:{self.server.server_port}", "anon_key": "k",
            "email": "a@b.c", "password": "p",
        }))
        plugin_src = (ROOT / "plugins" / "rg_score_tracker.py").read_text()
        (self.dir / "rg_score_tracker.py").write_text(plugin_src)
        self.db = str(self.dir / "daken_counter.db")
        con = sqlite3.connect(self.db)
        con.execute("CREATE TABLE results(id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, play_style INTEGER,"
                    " difficulty INTEGER, lamp INTEGER, score INTEGER, bp INTEGER, notes INTEGER, timestamp INTEGER,"
                    " option_battle INTEGER DEFAULT 0)")
        con.executemany(
            "INSERT INTO results(title,play_style,difficulty,lamp,score,bp,notes,timestamp) VALUES(?,?,?,?,?,?,?,?)",
            [("Estella", 0, 3, 4, 1500, 3, 1000, 1), ("Estella", 0, 3, 5, 1600, 2, 1000, 2),
             ("JET WORLD", 0, 2, 6, 700, 7, 800, 3), ("Unknown Song", 0, 2, 4, 100, 1, 500, 4),
             ("Estella", 0, 3, 0, 0, 0, 1000, 5)])
        con.commit()
        con.close()
        self.manager = PluginManager(self.dir, database_path=lambda: self.db)
        self.manager.load_all()
        self.assertTrue(self.manager.plugins["rg_score_tracker"].loaded,
                        self.manager.plugins["rg_score_tracker"].error)

    def tearDown(self):
        self.manager.shutdown()
        try:
            self.server.shutdown()
        except Exception:
            pass
        self.tmp.cleanup()

    def sync(self):
        """Presses the plugin's "Sync scores now" button and waits for its result."""
        done = threading.Event()
        out = {}

        def on_done(message, ok):
            out["message"], out["ok"] = message, ok
            done.set()

        self.manager.run_action("rg_score_tracker", "Sync scores now", on_done)
        self.assertTrue(done.wait(10), "the sync did not finish")
        return out["message"], out["ok"]

    def add_plays(self, *plays):
        con = sqlite3.connect(self.db)
        con.executemany(
            "INSERT INTO results(title,play_style,difficulty,lamp,score,bp,notes,timestamp,option_battle)"
            " VALUES(:title,:play_style,:difficulty,:lamp,:score,:bp,:notes,0,:option_battle)",
            [{**{"title": "Estella", "play_style": 0, "difficulty": 3, "lamp": 4, "score": 1500, "bp": 3,
                 "notes": 1000, "option_battle": 0}, **p} for p in plays])
        con.commit()
        con.close()

    def total_sent(self):
        return sum(len(v) for v in StubSupabase.scores.values())

    def state(self):
        return json.loads((self.dir / "rg_score_tracker.state.json").read_text())

    def live_play(self, play_id, score=1400, **kw):
        return {"id": play_id, "title": "Estella", "play_style": 0, "difficulty": 3, "lamp": 4,
                "score": score, "bp": 9, "notes": 1000, "option_battle": 0, **kw}

    def test_start_catches_up_then_each_play_is_sent_when_saved(self):
        self.manager.emit("app_start")
        self.assertTrue(wait_for(lambda: (self.dir / "rg_score_tracker.state.json").exists()))
        self.assertEqual(self.state()["lastId"], 5)
        self.assertEqual(StubSupabase.scores[1][-1]["ex_score"], 1600)  # best of the history
        before = len(StubSupabase.scores[1])
        self.manager.emit("result_saved", self.live_play(6, score=1700, lamp=5))
        self.assertTrue(wait_for(lambda: len(StubSupabase.scores[1]) == before + 1))
        self.assertEqual(StubSupabase.scores[1][-1]["ex_score"], 1700)
        self.assertTrue(wait_for(lambda: self.state()["lastId"] == 6))

    def test_play_screen_row_waits_for_its_result_screen_and_is_sent_once(self):
        self.sync()
        before = self.total_sent()
        self.manager.emit("result_saved", self.live_play(6, score=1000, lamp=None, detect_mode=1))
        time.sleep(0.3)
        self.assertEqual(self.total_sent(), before)  # waiting for the result screen
        self.manager.emit("result_saved", self.live_play(6, score=1750, lamp=5, detect_mode=3))
        self.assertTrue(wait_for(lambda: self.total_sent() == before + 1))
        time.sleep(0.3)
        self.assertEqual(self.total_sent(), before + 1)
        self.assertEqual(StubSupabase.scores[1][-1]["ex_score"], 1750)

    def test_play_screen_row_is_sent_as_it_is_if_no_result_screen_comes(self):
        self.sync()
        self.add_plays({"score": 1800, "lamp": 5})  # row 6 in the database
        before = self.total_sent()
        mod = sys.modules["daken_plugin_rg_score_tracker"]
        mod.PLAY_ROW_WAIT = 0.2
        self.manager.emit("result_saved", self.live_play(6, score=1800, lamp=5, detect_mode=1))
        self.assertTrue(wait_for(lambda: self.total_sent() == before + 1))
        self.assertTrue(wait_for(lambda: self.state()["lastId"] == 6))

    def test_closing_daken_sends_plays_still_waiting(self):
        self.sync()
        self.add_plays({"score": 1850, "lamp": 5})  # row 6
        before = self.total_sent()
        self.manager.emit("result_saved", self.live_play(6, score=1850, lamp=5, detect_mode=1))
        self.manager.emit("app_exit")
        self.assertTrue(wait_for(lambda: self.total_sent() == before + 1))

    def test_play_before_catch_up_is_sent_but_does_not_move_the_position(self):
        self.manager.emit("result_saved", self.live_play(9))
        self.assertTrue(wait_for(lambda: 1 in StubSupabase.scores))
        time.sleep(0.3)
        self.assertFalse((self.dir / "rg_score_tracker.state.json").exists())  # plays 1-5 are still unsent

    def test_failed_send_keeps_the_position_and_the_button_resends_it(self):
        self.sync()
        self.add_plays({"score": 1900, "lamp": 6})  # row 6 in the database
        StubSupabase.fail_writes = True
        self.manager.emit("result_saved", self.live_play(6, score=1900, lamp=6))
        time.sleep(0.5)
        self.assertEqual(self.state()["lastId"], 5)
        StubSupabase.fail_writes = False
        message, ok = self.sync()
        self.assertTrue(ok, message)
        self.assertEqual(StubSupabase.scores[1][-1]["ex_score"], 1900)
        self.assertEqual(self.state()["lastId"], 6)

    def test_first_sync_sends_best_per_chart_then_only_new_plays(self):
        message, ok = self.sync()
        self.assertTrue(ok, message)
        sent = {cid: rows[-1] for cid, rows in StubSupabase.scores.items()}
        self.assertEqual(sent[1], {"chart_id": 1, "ex_score": 1600, "clear_lamp": "HARD_CLEAR", "miss_count": 2})
        self.assertEqual(sent[2]["clear_lamp"], "EX_HARD_CLEAR")
        self.assertEqual(set(sent), {1, 2})  # unknown title and no-lamp play not sent
        self.assertEqual(len(StubSupabase.scores[1]), 1)  # history collapsed to one best row
        self.assertIn("1 play(s) matched no chart", message)
        self.assertIn("Unknown Song", (self.dir / "rg_score_tracker.unmatched.txt").read_text())
        self.assertEqual(self.state()["lastId"], 5)

        # nothing new: nothing sent
        before = self.total_sent()
        self.assertEqual(self.sync(), ("Nothing new since the last sync.", True))
        self.assertEqual(self.total_sent(), before)

        # a new play is sent by the next sync, on its own
        self.add_plays({"score": 1400, "bp": 9})
        message, ok = self.sync()
        self.assertTrue(ok, message)
        self.assertEqual(len(StubSupabase.scores[1]), 2)
        self.assertEqual(StubSupabase.scores[1][-1]["ex_score"], 1400)
        self.assertEqual(self.state()["lastId"], 6)

    def test_skips_and_matching_rules(self):
        self.sync()
        before = self.total_sent()
        self.add_plays(
            {"lamp": 0},                       # no lamp
            {"option_battle": 1},              # battle
            {"score": 2100},                   # above 2 x notes
            {"title": "Nope"},                 # unmatched
            {"title": "shooting star", "notes": None},  # ambiguous, no note count
        )
        self.sync()
        self.assertEqual(self.total_sent(), before)
        self.add_plays(
            {"title": "shooting star", "notes": 800},
            {"title": "shooting star", "notes": 1200},
            {"title": "A MINSTREL 〜 ver. short-scape 〜", "play_style": 1, "difficulty": 4, "notes": 2000, "score": 3000},
            {"lamp": 7, "bp": -1},             # full combo, BP -1 -> none
        )
        self.sync()
        self.assertEqual(StubSupabase.scores[3][-1]["chart_id"], 3)
        self.assertEqual(StubSupabase.scores[4][-1]["chart_id"], 4)
        self.assertEqual(StubSupabase.scores[5][-1]["ex_score"], 3000)
        self.assertEqual(StubSupabase.scores[1][-1]["miss_count"], None)

    def test_catalog_pages_and_relogin_after_refused_token(self):
        self.sync()
        self.assertEqual(len(StubSupabase.charts), 2305)
        StubSupabase.logins += 100  # invalidates the token the plugin holds
        self.add_plays({"score": 1700, "lamp": 5})
        message, ok = self.sync()
        self.assertTrue(ok, message)
        self.assertEqual(StubSupabase.scores[1][-1]["ex_score"], 1700)
        self.assertGreaterEqual(StubSupabase.logins, 101)

    def test_failed_sync_reports_an_error_and_keeps_its_position(self):
        self.sync()
        self.add_plays({"score": 1700, "lamp": 5})
        StubSupabase.reject_first_write = False
        self.server.shutdown()
        self.server.server_close()
        message, ok = self.sync()
        self.assertFalse(ok)
        self.assertEqual(self.state()["lastId"], 5)  # the play is sent by the next sync

    def test_missing_settings_file_reports_an_error(self):
        (self.dir / "rg_score_tracker.json").unlink()
        manager = PluginManager(self.dir)
        manager.load_all()
        self.assertIn("rg_score_tracker.example.json", manager.plugins["rg_score_tracker"].error)
        manager.shutdown()


if __name__ == "__main__":
    unittest.main()

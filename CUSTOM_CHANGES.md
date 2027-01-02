# Changes in this fork (Cryto)

This is an unofficial fork of [dj-kata/inf_daken_counter_obsw](https://github.com/dj-kata/inf_daken_counter_obsw), licensed under Apache-2.0 like the original. It is not the official release.

## live-judge

During play, the WebSocket server now also sends a `live_judge` message each time the real-time judge counts read from the play screen change:

```json
{"type": "live_judge", "data": {"playing": true, "pg": 0, "gr": 0, "gd": 0, "bd": 0, "pr": 0, "cb": 0}}
```

The counts are for the current song only. When the song ends, `playing` is `false` with zero counts, and the usual `graph` message carries today's total including that song. An overlay can show today's total as `graph.today_judge` plus `live_judge` while `playing` is true.

Files: `notes_counter.pyw` (`process_play_mode`, play_end trigger), `src/result_database.py`, `src/websocket_server.py`.

## template/cryto/

Overlays matching the old v2 layout, for OBS browser sources. They read daken's WebSocket (host and port come from daken's settings through `out/websocket.css`, like the other templates; `?websocket_port=` / `?websocket_host=` in the URL override them), need no internet, and have transparent backgrounds.

- `judge.html`: the old judge counter (PG/GR/GD/BD/PR/CB, 64px). Uses `live_judge` for per-note updates during play; on the official daken it only updates at song end.
- `graph.html`: the old graph (one GD/GR/PG bar, total, "plays:N, rate:R%").
- `gauge.html`: the old "PGreat" source (current gauge type in large colored text, from the `option` message).

Play History and Song Record need no changes: use `template/v2/today_result.html` and `template/v2/history_cursong.html` as they are.

## Plugins (optional, off by default)

Tool > Plugins opens a dialog with **Enable plugins** (unticked by default) and a list of the plugins found, each with its own checkbox. Plugins are Python files in the `plugins` folder next to the app (`name.py`, or `name/__init__.py`). Changes apply after a restart. Nothing in `plugins` is imported unless the box is ticked, because a plugin is ordinary Python code and runs with the app's permissions.

A plugin defines `register(api)` (and optionally `PLUGIN_NAME` and `PLUGIN_DESCRIPTION`) and subscribes to events with `api.subscribe(event, handler)`. For work that should only run when the user asks, `api.add_action(label, function)` adds a button for the plugin in the Plugins dialog; the function runs on its own thread and may return a message that the dialog shows (an exception is shown as an error).

- `app_start`: once, after all plugins are registered.
- `result_saved`: a play was stored for the first time; the payload is that row of the `results` table as a dict (`id`, `title`, `play_style`, `difficulty`, `lamp`, `score`, `bp`, `notes`, `timestamp`, ...; enums as their integer values, see `src/classes.py`).
- `app_exit`: once, while the app closes.

Handlers run one after another on a background thread, so a slow one (a network call) never slows screen recognition. An exception in a plugin is logged and nothing else is affected. `api.plugin_dir` is the plugins folder (keep a plugin's settings there), `api.database_path` is the current account's `daken_counter.db`, `api.logger` writes to the app log. A plugin can only import what the build bundles (standard library and the app's own dependencies).

Files: `src/plugins.py` (loader), `src/plugin_dialog.py` (dialog, plugin action buttons), `src/result_database.py` (`on_results_saved` callback, called from `persist_one()` for each play stored or completed one at a time), `src/config.py` (`enable_plugins`, `disabled_plugins`), `notes_counter.pyw`, `src/main_window.py`, `src/ui_en.py`, `src/ui_jp.py`, `setup.py` (copies `plugins/` into the build), `tests/test_plugins.py` (`python -m unittest discover -s tests`).

### plugins/rg_score_tracker.py

Sends plays to the IIDX scores of [rg-score-tracker](https://github.com/Cryto/rg-score-tracker). Copy `plugins/rg_score_tracker.example.json` to `rg_score_tracker.json` in the same folder and fill in your site's Supabase URL, anon key and your site login (this file stays on your PC and is git-ignored), then enable plugins and restart. Every play is sent right after daken saves it. At start it also sends plays saved while daken was closed or the plugin was off (the first time: the best of each chart in the whole play log). Tool > Plugins has a **rg-score-tracker sync: Sync scores now** button that does the same catch-up by hand, for example after a failed send; the saved position only moves forward while nothing earlier is waiting, so a failed play is never skipped. Each new play is sent on its own, so each also lands in the chart's score history. Charts are matched by title, play style and difficulty (note count settles songs that share a title). Plays that match no chart are listed in `plugins/rg_score_tracker.unmatched.txt`. Skipped: no lamp, battle plays, and EX above twice the chart's note count.

## Updater closes the app first

After "Update now", the app hands over to `update_daken.ps1` (in the app folder) and quits. The script waits up to 30 s for daken to close and then ends it, downloads the release zip with `curl.exe`, checks GitHub's SHA-256, extracts with `tar.exe`, checks the packaged version, copies the files (same `robocopy` as before, `version.txt` last), removes `tmp` and restarts daken. Nothing in the app folder changes until the download is verified, and settings and play history are never part of the zip. Progress and errors show in its own console window and in `update_install.log`. If the script is missing or cannot start, the old in-app download is used. Before this, the download ran inside the running app, which was very slow.

`.github/workflows/test-updater.yml` runs the script on a Windows runner against a fake app folder (closes a running process, installs, keeps user files, refuses a wrong SHA-256).

## Windows build

`.github/workflows/build-windows.yml` builds the distribution folder with cx_Freeze on a GitHub Windows runner (run it from the Actions tab, or it runs when files on `live-judge` change) and uploads it as the `inf_daken_counter-cryto` artifact. The inf-notebook `resources` folder is not included, because it is generated by running inf-notebook: copy `infnotebook\resources` from an installed daken into the built folder.

## Updates come from this fork

daken's built-in updater reads Releases of `Cryto/inf_daken_counter_obsw-cryto` (not the official repo).
Version scheme: official version plus a build number, e.g. `3.5.0.1`, `3.5.0.2`; after syncing official 3.6.0 the next build is `3.6.0.1`.
To release: on GitHub go to Releases > Draft a new release, create the tag `v.<version>` (e.g. `v.3.5.0.2`) on branch `live-judge`, and publish. The Build Windows workflow writes the version into `version.txt`, builds, zips `inf_daken_counter/` as `inf_daken_counter.zip` and attaches it to that Release. daken then offers it on start (if auto-update is on) or via Help > check for updates. Tags need the `v.` prefix (the updater splits on it).

## Automatic official updates

`.github/workflows/sync-upstream.yml` runs only when started by hand from the Actions tab (Run workflow); it no longer has a schedule. If dj-kata has a newer official release, it merges it into `live-judge`, sets the version to `<official>.1`, and dispatches the build, which publishes the Release. On a merge conflict it opens an issue and changes nothing. The build fails (and nothing is published) if live_judge, the updater repo or `template/cryto` are missing after a merge.
Manual release: Actions > Build Windows > Run workflow on `live-judge` with `tag` = `v.<version>`.

## Play log ranks on every play

`template/cryto/today_result.html` is a copy of `template/v2/today_result.html` whose rank column shows A / AA / AAA / MAX- / MAX on every play, not only on a new best (MAX- = 17/18 or higher; B and below hidden). It is a separate copy so official changes to the v2 file don't conflict. It is on the "Cryto Edition" tab of the OBS Templates catalog.

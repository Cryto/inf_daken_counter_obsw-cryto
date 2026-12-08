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

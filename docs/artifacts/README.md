# Published artifacts

⚠️ **THE PUBLISHED PAGE PERSISTS; THE SOURCE DID NOT.** Both of these were written into a
session scratchpad, which is exactly as durable as the session. An artifact you cannot
regenerate is a screenshot, so the generator lives in the repo now.

| page | url | source |
|---|---|---|
| **Carry Frames** — runs, turn by turn, snap to whistle | https://claude.ai/code/artifact/5ec8c117-4f72-4c5c-957d-1ad532132f87 | `tools/viz/` — run `build.py` |
| **Route Geometry** — pass routes and coverage | https://claude.ai/code/artifact/c779f8ab-f29c-414a-9e5e-01246d2a7298 | `route_geometry.html` here, built before the generator existed |

⚠️ **TO UPDATE A PAGE RATHER THAN CREATE A SECOND ONE**, republish at the same file path in
the same conversation, or pass its URL explicitly. Publishing without the URL from a fresh
conversation makes a duplicate and leaves the original stale.

`tools/viz/build.py` regenerates Carry Frames from the live engine, so the page shows what
the model does NOW rather than carrying baked data. `route_geometry.html` predates the
exporter and is kept as built; `tools/export_resolved.py` now covers passes too, so a
replacement would be generated the same way.

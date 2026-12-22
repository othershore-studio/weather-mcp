# CLAUDE.md — weather-mcp

Context for Claude Code sessions in this repo. Read `~/.claude/mcp-server-standard.md` first — this server
follows it; `C:\Code\forge-mcp` is the reference implementation. This file records the *why* so a future
session doesn't undo a deliberate choice.

## What this is

A thin MCP server over **Open-Meteo** (free, **no API key**, global) that returns, for a location, both:
- **structured weather DATA** in the result's text block — what the LLM reasons over and answers from; and
- a **weather card** for the human: a rendered image as a short-lived **capability link** (`card_url`), not
  base64; or, where no link can be served, a monospace **text card**.

Built because OpenWebUI's existing weather *tool* returned only an image → the model got no data to reason
over. The fix is a tool that returns data as text AND the card as a link (so a non-vision local model still
answers from the data, while the human sees the card). Deploys behind mcpo → OWUI, same
as igepn-mcp / news-mcp.

## Deliberate choices (don't undo)

- **Open-Meteo, not Pirate Weather / OpenWeatherMap.** Keyless beats one-more-key (no secret to manage),
  it's global (covers Quito), and it's a sanctioned open API (data-access *with the grain* — no scraping).
  weather-mcp stays decoupled from any home-automation stack on purpose.
- **Image as a LINK, never base64** (mcp-server-standard §4). A card is small, but the principle holds: the
  card is served at `/img/<token>` (unguessable capability name, TTL GC, path-traversal-safe) exactly like
  forge-mcp's full-res images. `WEATHER_PUBLIC_URL` **must be browser-reachable** — OWUI loads the card
  client-side, so it can't be an internal container IP; use a LAN DNS name or `host:port` the user's
  browser can reach. Without `WEATHER_PUBLIC_URL` set, `card="auto"` gives the text card instead.
- **`card_markdown` in the result for both forms; the `note` depends on the form** (standard §9). A client
  such as llaminGO draws an image card from the result's `card_markdown` itself, not from the model's
  reply, and tells the model not to output a markdown image link. Telling the model to "include it
  unchanged" then contradicts the client: a small model duplicates the card, a capable one reads the
  conflict as a possible prompt injection. But asserting the opposite ("shown automatically") was wrong in
  Claude Code, which draws nothing. The same server serves both, and the server can't know which client
  draws images (keeping a list of client names doesn't scale). So the image note **yields to the client**:
  "if your client says this image is already shown, reply with a short caption; otherwise include
  `card_markdown` unchanged". The tool never contradicts the host, because it tells the model the host
  wins. `card="text"` → always "include `card_markdown` unchanged" (nothing else draws a text fence). Keep
  `card_markdown` in image results: removing it makes the card disappear on llaminGO. Tests pin both notes.
- **The image is also a typed `resource_link` block** (uri = `card_url`, `image/png`, annotations
  `audience: ["user"]`), next to the JSON text block. That is the spec's standard way to point at
  out-of-band content, so a client that understands typed content can draw the card without parsing our
  JSON. Not yet verified how llaminGO / Claude Code display it — if one shows the card twice, that's the
  place to look. The next standard step, when a client used here supports it, is MCP Apps (the client
  advertises it in `capabilities.extensions` at initialize — a real signal, unlike client names).
- **Text card where no link can work** (textcard.py). Over stdio nothing serves `/img/<token>`, so an image
  link would be dead; `card="auto"` therefore resolves by **transport + `WEATHER_PUBLIC_URL`**
  (`build_server(settings, transport)`), not by guessing the client. Transport alone doesn't identify the
  client: Claude Desktop can reach the same server over stdio *or* over HTTP (as a connector), and some
  clients won't show remote images. So the caller can override per call with `card="text"`/`"image"`/
  `"none"`, and the resolved form is echoed in `card` (standard §5). `"image"` that can't be served falls
  back to text with a `card_note` rather than being refused: the data is still what the caller wanted.
  The text card is box-drawing + pure-ASCII icons, measured in terminal cells (East-Asian wide characters
  count 2) so the frame stays aligned, and capped at 4 days to stay under 80 columns; the full forecast is
  in the data. Daily condition names **wrap** onto extra lines instead of being cut ("Thunderstorm …" hid
  the hail), and a long place shortens the same way as on the image card (`place_variants`). It costs a few hundred tokens of context, which is why it isn't sent alongside an image.
- **Stateless** (standard §5): no cache, no DB. Inputs pass through verbatim; resolved coordinates + units
  are echoed so a result is reproducible. The caller owns any state.
- **All four hints explicit** on both tools (standard §1): read-only, non-destructive, idempotent,
  **openWorld = true** (both reach the public Open-Meteo API — judged by behaviour, not name).
- **ok / refused / error** result contract (standard §3): a place that matched nothing is a *refused* (with
  `advice`), never an exception; Open-Meteo unreachable is an *error*. Never a silent empty result.
- **No bundled assets, but a system font** (card.py). Pillow's built-in font has **no accented letters**
  ("Autónoma" drew a missing-glyph box), so the card uses a system TrueType font: DejaVu Sans (the
  Dockerfile installs `fonts-dejavu-core`), else Segoe UI / Arial / Helvetica, or `WEATHER_CARD_FONT`;
  the built-in font is only the last resort. CJK place names still need a CJK font via `WEATHER_CARD_FONT`.
  Icons are primitives drawn at 2x and downsampled (smooth edges), every shape proportional to its size.
  The header is laid out on **baselines with measured font heights**, not fixed pixel offsets: DejaVu
  (deployed) is taller than Segoe UI (local), and fixed offsets crowded "26°C" against the condition
  line. The details line shrinks (19→15 px) if it would run past the right edge.
- **The cloud has three UNEQUAL puffs** on a flat base. The first version had two equal round lobes side
  by side, which read as a bust, not a cloud. Keep the asymmetry.
- **The picture may shorten the place** ("Buenos Aires, Ciudad Autónoma de Buenos Aires, Argentina" →
  "Buenos Aires, Argentina", then "…") so it never runs off the card or under the icon; the full place is
  always in the data. Numbers round **half up** on both cards (Python's `round` gives 2.5 → 2).

## Default location = city-level, never home PII

`WEATHER_DEFAULT_LAT/LON/NAME` defaults to **Quito city centre** (public, city-level). The **home
coordinates are location PII** and belong in a secret store at deploy time, never in this repo. Don't hardcode a precise home default.

## Layout

`src/weather_mcp/`: `config.py` (env settings), `openmeteo.py` (forecast + geocoding client, WMO code map —
the MockTransport target), `card.py` (PNG render), `textcard.py` (monospace text card), `server.py` (tools + status contract + `/img` +
`BearerAuth`), `__init__.py` (`main()` / argparse / stdio|http). Tools: **get_forecast**, **geocode**.

## Tests

`tests/test_tools.py` — calls each tool by name through the server against a `FakeOpenMeteo`
(`httpx.MockTransport`, no network): asserts title + all four hints in the wire JSON, the data+card result (image link over HTTP, an aligned text card over stdio or on request),
geocode-then-forecast, and refused/error. `uv run pytest`. Behind the LAN TLS proxy, `uv` needs
`--system-certs` (sync/run).

## Not built yet (documented layers, add when wanted)

- **Alerts / air-quality / historical** — Open-Meteo has air-quality + archive APIs; add as tools if useful.
- **Hourly forecast** — currently current + daily only.
- **Richer card** — a background per condition/time-of-day if the card feels plain.

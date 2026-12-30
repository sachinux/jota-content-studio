# JOTA Content Studio 1.3 • Explore → Learn → Create

Local planning tool: goal -> brief -> reference -> packet -> validated JSON -> decision. No paid model, no posting, no scraping. Streamlit on 127.0.0.1, SQLite on disk.

## Release 1.2: what changed

Explore is the default. Discover videos, save a Reel, learn from it, and only then (optionally) create for JOTA. Product and goal are required only in **Create for JOTA**.

| Section | Needs | Does |
|---------|-------|------|
| Explore | nothing | Discover (YouTube, on click), Save a Reel (Instagram or YouTube link), status panel |
| Learnings | a saved link | One question at a time, learning packet, import lesson, library, patterns |
| Create for JOTA | product and a goal you confirm | The unchanged brief → packet → import → decide flow, all 50 formats |

### Two modes (toggle at the top, remembered between sessions)

| | Automated (default) | Manual |
|---|---|---|
| Discover | One click. The app picks topics, India, last 7 days. Also reads an existing Apify dataset if you set one. | Same, plus topic, language and 7/30-day choices |
| Add a link | Hidden | **Save a Reel** form (Instagram or YouTube) |
| Instagram | Only from an imported dataset | Same, or paste a link |

The header uses your `jota-wordmark.svg` (copied to `assets/`) on Deep Forest.

### Release 1.3 additions

- **Explore ranks and explains.** Results are ranked within each search, with the reasons, what was unavailable, and a reliability label (never above Medium from one fetch). Results with too little data go to a review queue. A YouTube trending-chart lane for India is included.
- **Full breakdown.** 14 dimensions per video, each marked *From your notes*, *AI assumption* or *Not known yet*. Quotes are checked against your notes.
- **My taste so far.** Counts of your own reactions, tags and verdicts.
- **After posting.** Log real results for approved ideas. They are stored apart from your verdict and go into the next packet.
- **Paste the YouTube key in the app** (Explore → Status). It is saved only in `.env`.

### Release 1.4: Gemini video analysis

- **Where:** Learnings, on any saved YouTube video, or the "Analyse with Gemini" button on a Discover card.
- **Key:** free key from aistudio.google.com/apikey. Paste it in the app. It goes only into `.env` as `GEMINI_API_KEY`.
- **What it sends:** the canonical YouTube link (first 3 minutes) and, only if you add them, comments. Nothing is downloaded. Click-only. Free tier.
- **Output:** observe, attention, psychology, creative execution, audience response and three lessons. Each point is labelled OBSERVED, EVIDENCED, INFERRED, RECOMMENDED or UNKNOWN, then checked against `Analysis.schema.json` and the rules in `jota/analysis.py`.
- **Cache:** results are kept in `data/jota.db` (`analyses`). A repeat with the same video and comments costs nothing. A fresh run keeps the old version.
- **JOTA adaptation:** optional. You choose product and goal. Uses `Brand.md`, the 50 formats and `Adaptation.schema.json`.
- **Prompts:** `Analysis-Prompt.md` and `Adaptation-Prompt.md`. Editing one starts a fresh cache.
- **Limits:** needs a public YouTube video. Gemini can be wrong. Timestamps are checked to lie inside the video, not against the footage, so use the player in Scene timeline.

### Design pass (jota-ui)

Implements `docs/design/GUIDELINES.md`. The review and evidence are in [docs/design/DESIGN-REVIEW.md](docs/design/DESIGN-REVIEW.md).

- **Navigation:** Explore, Notebook, Create, Settings. Internal page ids are unchanged.
- **Brand:** theme tokens in `.streamlit/config.toml`. The lime action button, lilac "One possible explanation" panel, chips and 44 px targets are scoped CSS in `app.py`.
- **Explore:** six cards at a time with **Show more**. Thumbnails are loaded by your browser from `i.ytimg.com`, built from the video ID. They are never stored. The score sits under "Why this was picked".
- **Notebook:** the lesson comes first. Reactions are chips with "I liked it but don’t know why" always visible.
- **Create:** goal (Remember JOTA, Stop the scroll, Want the product, Feel something), then product, then feeling. The rest is under "More details".
- **Text safety:** `ui/common.safe()` no longer double-escapes quotes, apostrophes and ampersands.

### Guide and tooltips

- **Settings → Help** (top nav) renders [GUIDE.md](docs/GUIDE.md), the first-time walkthrough. Settings also holds Connections (keys, status) and Data.
- First launch shows a banner: "Open the Guide" or "Not now". The choice is remembered.
- Main controls carry a "?" tooltip. Text lives in `ui/tips.py`.

### Turn on YouTube discovery (local only)

1. Google Cloud: enable **YouTube Data API v3**, create an API key, restrict it to that API.
2. Paste the key into the masked field in Explore → Status, or into `.env` after `YOUTUBE_API_KEY=`. Never paste it into chat or a prompt.
3. Restart: `.venv/bin/streamlit run app.py`.
4. Optional connectivity check: `.venv/bin/python docs/learning-update/discovery.py --live`.
5. In the app click **Discover videos**, open one link, then click **I opened a link and it was relevant**. Only then does Status say *Live and verified*.

### Learn handoff

After one observation, **Ask for a learning card** writes `exports/learning/<session_id>/packet.md`. Paste the shown instruction into your Claude Code session. It writes `lesson.json` beside the packet. Load it in the app, review, then Agree / Correct / Reject / Save privately.

### Data safety

The first start on an older database copies it to `data/backups/jota-v<old version>-<time>.db`, then migrates in one transaction. Explore results are never stored. Bookmarks keep platform, ID and a clean link only.

## Release 1.5: adaptive discovery

Discover plans its searches each click: 40% emerging, 30% your interests, 20% adjacent, 10% unexpected (weights in `jota/config.py` or `JOTA_DISCOVERY_WEIGHTS="40,30,20,10"`). Gemini suggests phrases when a key is set; otherwise built-in seed topics fill in. Gemini sees only your typed interests, your top lesson tags and this session's earlier searches. Its "emerging" ideas are guesses and are labelled that way. Only the YouTube chart lane is a verified source. Repeat searches and repeat videos are skipped within a session. Manual mode: Filters (optional) holds topic, your own search, interests, language and window.

## Release 1.5: the shorter workflow

Discover → **Learn from this** (saves, then Gemini watches) → **Create ideas for JOTA** → Brief (goal evidence, product) → **Generate ideas with Gemini** → preview → save → choose, post, record results. Results of three or more posts on the same metric feed back into the goal list and into Discover. The ChatGPT or Claude Code packet route is still there under "Use ChatGPT or Claude Code instead". `analysis.adapt()` (the older concept generator) is kept in the code and tests but no longer has a button.

## Release 1.6: autonomous analysis

Open the app, click Discover, and the top videos are analysed in the background. No Analyse button and no JSON exchange are needed for Gemini.

| Piece | File |
|---|---|
| Queue, worker, retries, restart recovery | `jota/analysis_queue.py` |
| One analysis: prompt, call, validate, repair, save | `jota/analysis_engine.py` |
| Gemini access, free models only | `jota/gemini_client.py` (over `jota/gemini.py`) |
| Checks before and after every request, limits, quota pause | `jota/governance.py`, `context/governance_config.yaml` |
| Evidence rules | `jota/evidence_validator.py`, `context/analysis_schema.json` |
| Seven creative-memory stores | `jota/creative_memory.py` |
| JOTA goals and formats from an analysis | `jota/recommendation_engine.py` |

Limits (5 per discovery, 15 per day) are application limits. Change them in `context/governance_config.yaml`. Settings → Automation shows the state and an advanced governance log.

**YouTube policy:** the score no longer uses likes for YouTube videos and says it is calculated independently of YouTube (developer policy III.E.4.h). Your own saved Create-tab YouTube snapshots (`origin youtube_api`) are not purged automatically; the policy limits stored API statistics to 30 days.

## Folder map

| Folder | Holds |
|---|---|
| `app.py`, `Open-JOTA.command`, `Open-JOTA.bat` | Entry point and launchers |
| `jota/` | Engine: database, packets, validation, connectors, Gemini |
| `ui/` | Streamlit screens |
| `context/` | Files shipped into packets: prompts, schemas, Brand, Formats, Start-Here |
| `docs/` | PRD, Discovery, Acceptance, GUIDE, `design/` review, `learning-update/` source |
| `examples/`, `tests/` | Isolated fixtures and tests |
| `data/`, `exports/`, `.env` | Your data and secrets (git-ignored) |

## Run on Windows (from GitHub)

**One time**
1. Install Python 3.11 or newer from python.org. Tick **Add python.exe to PATH**.
2. Clone the repo (GitHub Desktop, or `git clone <your-repo-url>`), or download the ZIP and unzip it.
3. Double-click `Open-JOTA.bat`. The first run creates `.venv` and installs the pinned packages (about 2 minutes, needs internet). The browser opens at http://127.0.0.1:8501.
4. Add your keys in the app: **Explore, status panel**. They are written to `.env` on your PC only.
   - YouTube Data API key (Google Cloud, YouTube Data API v3). Needed for Discover.
   - Gemini API key (Google AI Studio, free tier). Needed for analysis and idea generation.

**Every day:** double-click `Open-JOTA.bat`. Close the black window to stop the app. Keep the window open while analyses run, because the worker lives inside the app.

| Problem | Fix |
|---|---|
| "Python is not installed" | Reinstall Python and tick Add to PATH, then run the .bat again |
| Install failed | Check internet or the company proxy, run the .bat again |
| Port 8501 in use | Close the other JOTA window, or edit `PORT` in the .bat |
| "Retrying after server" on a card | Gemini free tier is overloaded. It retries by itself, up to 3 attempts, 3 minutes apart |
| Data from the Mac | Copy the `data/` folder over by USB or private cloud. Skip for a fresh start |

Windows was not tested by the author. The code has Windows branches (file lock, launcher) that run only there.

## Host on Streamlit Community Cloud (optional)

The app has no accounts, so a hosted copy is protected by one shared password. Without it a hosted copy refuses to run.

1. Go to share.streamlit.io, sign in with GitHub, **Create app**, pick `sachinux/jota-content-studio`, branch `main`, main file `app.py`.
2. **Advanced settings**: Python 3.12. In **Secrets** paste (your own values, never in chat or in git):
   ```
   JOTA_HOSTED = "1"
   JOTA_APP_PASSWORD = "a long password only you know"
   YOUTUBE_API_KEY = "..."
   GEMINI_API_KEY = "..."
   ```
3. Deploy. Open the URL, enter the password.

| Limit of the free host | Effect |
|---|---|
| Disk is wiped on restart or redeploy | Saved library, analyses and results disappear. Use the hosted copy for a demo, not as your notebook. |
| App sleeps after inactivity | Background analysis stops while it sleeps. Open the app to wake it. |
| Shared quota | Everyone with the password spends your YouTube and Gemini free quota. |

## Push to GitHub (from the Mac)

```bash
git remote add origin https://github.com/<you>/<repo>.git   # create the repo on github.com first, private
git push -u origin main
```

Never committed: `.env`, `data/`, `exports/`, `.venv/`. Check `git status` before every push.

## Setup (Python 3.11+)

```bash
uv venv --python 3.12 .venv            # or: python3.12 -m venv .venv
uv pip install --python .venv/bin/python -r requirements-dev.txt   # or: .venv/bin/pip install -r requirements-dev.txt
```

## Run

```bash
.venv/bin/streamlit run app.py         # http://127.0.0.1:8501
.venv/bin/python -m pytest -q          # tests
```

## Where data lives (all git-ignored)

| What | Path |
|------|------|
| Database | `data/jota.db` |
| Packets | `exports/<packet_id>/packet.md` |
| Returned ideas | `exports/<packet_id>/ideas.json` (you or Claude Code writes it) |
| YouTube key (optional) | `.env` -> `YOUTUBE_API_KEY=` |

Back up `data/` and `exports/` to keep history. Override with `JOTA_DATA_DIR` / `JOTA_EXPORT_DIR`.

## Five-minute walkthrough

1. **Brief.** Pick a goal (no default), product, occasion, up to four confirmed truths. Emotion needs a named feeling. Saves as you type.
2. **References.** Paste an Instagram or YouTube link, write what you saw, add any metrics you can see (blank = unknown). Up to ten.
3. **Packet.** Export. Status shows *Awaiting analysis*. Copy the instruction shown (it is read from `Start-Here.md`).
4. **Analyse.** Give Claude Code that instruction, or upload `packet.md` to ChatGPT and ask for JSON only. Result goes in `exports/<packet_id>/ideas.json`.
5. **Import.** Tab 4: load the file or paste. Preview shows errors or the ideas. Save writes everything in one transaction.
6. **Decide.** Tab 5: compare, open the full production brief (copy button), approve, revise or reject with a reason. Revise exports a new linked packet. Past decisions (max five, same goal or product) ride along in the next export.

## Rules the app enforces

- No generation without goal, product, one source; Emotion needs a feeling.
- Only instagram.com and youtube.com links; stored as normalised platform + ID; never fetched.
- Every export is a new packet ID. Nothing reviewed is overwritten. A saved result cannot be replaced.
- Third-party and model text is JSON-escaped in the packet, escaped in the UI, never executed.
- Import checks JSON Schema 2020-12 plus the semantic rules in `Acceptance.md`. Invalid input saves nothing.

## Tested and not tested

| Area | Status |
|------|--------|
| Manual loop, validation, decisions, restart persistence, packet safety | Automated tests (fixtures from `examples/` used only in tests) |
| UI states (empty, saved, awaiting, failed import, no-fit) | Streamlit AppTest |
| YouTube Explore discovery and Create-flow client | Fixtures and mock transport only. **Live API not verified: no key on this machine** |
| Instagram dataset import (Apify) | Fixture only. Not configured. Not live discovery |
| Explore, Learn, transfer, migration, honest status | Automated tests with fixtures (no network) |
| Editorial review (Acceptance P0 last item) | Yours to do on a real session |

## Limitations

- Instagram is manual by design. Metrics there are owner-entered.
- Ranking is an editable experiment for choosing what to inspect, not a viral predictor.
- Optional post-performance logging is not built yet.
- YouTube API key is sent in the `X-Goog-Api-Key` header; not confirmed against the live service.

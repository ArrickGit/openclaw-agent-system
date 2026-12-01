# Auditable Agent Workflows on OpenClaw

> **Attribution.** I did not create OpenClaw or Hermes Agent. Both are open-source projects
> made by others:
>
> - **[OpenClaw](https://github.com/openclaw/openclaw)** (MIT license), a self-hosted AI
>   assistant, formerly known as Clawdbot and Moltbot. I use it as the platform my workflows
>   run on.
> - **[Hermes Agent](https://github.com/NousResearch/hermes-agent)** by Nous Research (MIT
>   license). I set it up as a second agent to help debug my workflows.
>
> What I built is described below: the workflows, their validation and state rules, and the
> demo code in this repository.

> **Sanitized showcase.** This is a public, privacy-safe write-up of personal workflows I run
> privately. It is **not** a copy of my private setup. Private configuration, prompts,
> credentials, infrastructure details, and real data have been left out on purpose. All code in
> `demo/` and all reports in `examples/` use **fictional, simulated data**.

I built a set of scheduled, auditable workflows on top of OpenClaw, an open-source,
self-hosted AI assistant. They turn natural-language requests and schedules into tool-using
workflows: a daily stock observer, a generic game-market monitor, a daily internship search, and
a home media-library workflow.
All three are designed around structured data, deterministic identifiers, validation, and safe
failure. I also set up Hermes Agent, an open-source agent from Nous Research, as a peer
engineering agent that helps me investigate failures and verify repairs.

---

## 1. What OpenClaw provides and what I built

| Layer | Provided by | What it covers |
|---|---|---|
| Agent runtime | **OpenClaw** (open source) | Model access, request routing, tool calling, memory, browser and shell tools, scheduled jobs, messaging |
| Debugging peer | **Hermes Agent** (open source, Nous Research) | A separate agent runtime, which I configured to investigate failures in my workflows |
| Workflows | **Me** | The stock observer, game-market monitor, internship search, and media-library workflow: their scanners, filters, identifiers, trackers, reports, and schedules |
| Reliability rules | **Me** | Validation before persistence, deterministic IDs, deduplication, outage-safe state changes, completion records, and safe failure |
| This repository | **Me** | The write-ups, simulated demos, tests, and the sanitized incident report |

The main design rule in my workflows is that **a plausible model response does not count as
success.** A workflow is only done when it has produced validated structured state, a report,
and (where it applies) a completion record. OpenClaw runs the agent. My workflows decide what
counts as done.

## 2. What my workflows add

| Capability | What it means in practice |
|---|---|
| Tool use with explicit contracts | Each step calls a tool with defined inputs and outputs, and the output is checked before the next step uses it |
| Context across runs | Watchlists, thresholds, previous lows, and tracked roles inform each run |
| Scheduled workflows | Recurring jobs run without a manual prompt and archive what they produce |
| Structured reports | Outputs are JSON and Markdown with fixed fields, not free-form chat |
| Validation and failure handling | Each stage checks its inputs; failed runs are marked failed, not "mostly done" |
| State reconciliation | Records from many sources are merged into one tracked state that survives partial outages |
| Agent-to-agent debugging | **Hermes Agent**, which I set up as a peer engineering agent, investigates failures in my workflows and proposes fixes |

## 3. Daily stock observer

A scheduled workflow that produces a daily market observation report.

- **Watchlist monitoring**: tracks a personal list of symbols each trading day.
- **Dynamic discovery**: scans broad market universes for companies behaving unusually,
  not just the names I already follow.
- **Signals used**:
  - movement relative to a benchmark index
  - volume compared with the recent average
  - five-day momentum
  - volatility / intraday range
  - recent news headlines for context
- **Structured archive**: every run saves a structured JSON report so results can be compared
  over time and audited later.
- **Freshness checks**: skips non-trading days and refuses to report on stale market data.
- **Research candidates, not recommendations**: discoveries are labeled as candidates for
  further research. The observer **does not execute trades** and has no brokerage access.

See [`examples/sample_stock_report.md`](examples/sample_stock_report.md) for a simulated report.

## 4. Generic game-market monitor

A scheduled workflow that watches an in-game player marketplace for unusually low prices.

- **Read-only browser collection**: reads selected market channels through a browser. It never
  posts, replies, or sends messages.
- **Explicit filters**: item, direction (buy vs. sell), and currency must all match the
  configuration.
- **Deterministic IDs**: each observation gets a SHA-256 ID computed from normalized fields,
  so the same listing seen on two scans gets the same ID.
- **Deduplication**: repeated observations are suppressed by ID.
- **New-low detection**: selects the lowest valid observation in a rolling time window and
  compares it with the previous low.
- **Run safety**: locks to prevent overlapping runs, cleanup checks for browser sessions,
  explicit failure state, and completion sentinels written only after a run succeeds.
- **No purchases, no outbound messages**: it observes and reports, nothing more.

A self-contained simulation lives in [`demo/observation_monitor.py`](demo/observation_monitor.py).
See [`examples/sample_game_market_report.md`](examples/sample_game_market_report.md) for a
simulated report.

## 5. Daily internship search

A scheduled workflow that finds tech internships, tracks them over time, and sends me a
daily message listing only what changed. The current version targets internships starting
in Summer 2027.

**Find and track only.** It never applies, never submits a form, and never contacts a company
or recruiter. Applying is always a manual decision.

### Two versions, kept apart

The first version searched one city and only startups. When my target changed, I built the
Summer 2027 search as a **separate copy** rather than editing the original in place. It covers
several countries and any company size. The two versions share nothing: separate trackers,
databases, history logs, and schedules. The original's data was left untouched, and the new
version went through a **dry-run review** before its first live write and before its schedules
were created.

### What it does

- **Many sources, one row per role**: reads public internship lists, public job-board and
  job-portal APIs, and employer careers sitemaps. A posting that appears in several places is
  matched to one tracked role, first by the board's own job ID, then by normalized company and
  title. A company's own board outranks third-party lists, which can be out of date.
- **Date-window rules that know the hemisphere**: roles starting outside the target window
  are hidden. That includes titles whose only year has already passed, such as "2026 Start",
  and terms longer than the window allows. Seasons are read by hemisphere: a "summer"
  internship starts mid-year in the north but around December in the south, so a southern
  *winter* internship is the one that fits.
- **Role categories and a Match tier**: only technical roles are kept (software, data/AI,
  quant). Each gets a **Strong / Good / Fair** tier for how close it is to what I'm looking
  for, and new rows are written best match first.
- **Explicit filters with reasons**: roles that clearly don't fit are hidden with a recorded
  reason, not silently dropped. Unclear cases stay visible. Requirements stated in a posting
  (such as work authorization or language) are recorded as a note rather than guessed.
- **Outage-safe closing**: a role is marked closed only after it is missing from a
  *successfully read* source on two scans in a row. A failed or blocked source never closes
  anything.
- **Split ownership of fields**: code owns posting state (Open / Closed / Not checked). I own
  the application status. Code sets only *New* on a new row, and *Closed* on a row still marked
  *New* whose posting closed. It never changes Approved, Applied, Interviewing, Offer, or
  Rejected, and never overwrites a field I edited.
- **Verified persistence**: the daily run writes to the tracker, reads everything back, and
  reports anything that didn't save. Failed writes stay queued and are retried in the same
  order on the next run. Each run also has a time budget for writes, and the rest wait for
  the next run.
- **Deadline alerts**: the daily message flags tracked roles whose listing closes within
  seven days.
- **Polite, rate-limited collection**: sources that throttle get a small daily request budget
  with fixed spacing, and the run stops asking a source after three refusals in a row.
  Sitemaps are used only where the site's robots rules allow it.
- **Respects blocks**: sites that refuse scripted requests or forbid automated collection are
  left alone and checked by hand. The search does not try to get around them.
- **Code collects, the agent researches**: a deterministic scanner does the collecting. The
  agent handles only the judgment-heavy parts, such as filling in company facts and suggesting
  leads from search results, which it never opens on sites that forbid automation.

A simulation of these rules lives in
[`demo/internship_tracker.py`](demo/internship_tracker.py). See
[`examples/sample_internship_report.md`](examples/sample_internship_report.md) for a simulated
daily message.

## 6. Home media library

An event-driven workflow for my home media server, which runs
[Jellyfin](https://jellyfin.org/) (an open-source media server I did not create). I send
OpenClaw a download link and say whether it is a movie, TV show, anime or concert. OpenClaw
runs one command. Everything after that is deterministic code that I wrote.

**The agent only queues what I send.** It never searches for downloads, never picks one
itself, never deletes files, never changes the download client's settings. Downloads never seed: each one is
set to stop the moment it completes.

### What the code does

- **Picks the folder and the drive**: the library spans two drives. A new download goes to
  the first drive that will still have a 300 GB reserve once everything already downloading
  to it finishes. A new season, or another day of the same concert, stays on the drive that
  already holds the rest. If no drive has room, nothing is added and the agent tells me why.
- **Keeps unfinished files out of the library**: downloads in progress sit in a hidden
  staging folder on the same drive, so the media server never shows half-finished files and
  the final move is an instant rename.
- **Converts Blu-ray disc folders losslessly**: when a download contains a disc folder, a
  completion hook copies the main title (and real extras) into single files without
  re-encoding. Decoy playlists that loop one clip are skipped. Each output is checked against
  its playlist's length, and the disc folders are deleted **only after every output passed**.
  One conversion runs per disc set, under a lock, with progress recorded for the status view.
- **Tidies concert releases**: in each folder, the main video is renamed after the folder
  only when it is clearly the main one (at least 5× bigger than the next video). The rest move
  into `extras/`. Anything less clear-cut is left alone, and nothing is ever overwritten.
- **Sorts anime apart**: anime series and anime films have their own libraries. The agent
  decides series or film from the release name using written rules, and asks me when it
  can't tell.
- **Shows its state honestly**: a terminal dashboard lists downloads, drive space (now and
  after pending downloads), drive temperatures, and conversion progress. A conversion counts
  as running only while its lock is held, so a stopped job shows as waiting, not converting.
- **Server summary at login**: logging in over SSH prints temperatures, memory and swap, disk
  space per drive, the state of each service, active downloads, and pending updates.

A simulation of the drive choice, playlist selection, verify-then-delete conversion, and
concert tidy-up lives in [`demo/media_library.py`](demo/media_library.py). See
[`incidents/bluray-decoy-playlists.md`](incidents/bluray-decoy-playlists.md) for a real bug
(sanitized) in the conversion step.

## 7. Hermes: peer engineering agent

[Hermes Agent](https://github.com/NousResearch/hermes-agent) is an open-source agent made by
Nous Research. I run it separately from OpenClaw and set it up as a peer engineering agent that
helps debug my OpenClaw workflows. The agent itself is theirs. The role, the rules below, and
the review-and-verify process are what I set up.

- Investigates failures in my OpenClaw workflows
- Reviews logs and evidence to find the failing stage
- Produces **sanitized** incident reports (see [`incidents/`](incidents/))
- Suggests the **smallest safe repair** instead of broad rewrites
- Requires verification: a fix counts only after the affected workflow is rerun and passes
- Never exposes credentials, and never changes systems without my authorization

## 8. Engineering lessons

- **Idempotency**: rerunning a workflow on the same inputs must not create duplicate alerts
  or records.
- **Absence is not evidence when a read failed**: state only changes on data that was
  actually read successfully.
- **Clear ownership of fields**: automation owns posting state; the human owns decisions.
- **Change by copy, not in place**: a new version runs beside the old one with its own
  state, and goes live only after a dry run.
- **Be a polite client**: budget requests, back off on refusals, and never work around a block.
- **Deterministic identifiers**: IDs come from normalized content, not from scan order or
  wall-clock time.
- **Validation before persistence**: bad data is rejected at the boundary before it is
  stored or acted on.
- **Safe failure**: if any invariant breaks, the run is marked failed and nothing is delivered.
- **Auditable state transitions**: every run records which stages it passed through.
- **Separation of concerns**: observation, classification, persistence, and delivery are
  separate stages with their own checks.
- **External actions only after validation**: messages go out only after the data behind
  them has been validated.
- **Destructive steps last**: originals are deleted only after every output has been checked.
- **Verify independently of the decision**: a check that compares an output with the input
  it was made from can't catch a wrong choice of input.

See [`incidents/observation-id-validation.md`](incidents/observation-id-validation.md) and
[`incidents/bluray-decoy-playlists.md`](incidents/bluray-decoy-playlists.md) for real classes of
bug (sanitized) that taught several of these lessons.

---

## Repository layout

```
openclaw-agent-system/
├── README.md                  # this file
├── ARCHITECTURE.md            # request and scheduled-workflow architecture
├── SECURITY.md                # what was excluded and why
├── DRIVEWEALTH_APPLICATION.md # application write-up
├── demo/
│   ├── agent_runtime.py           # minimal tool-using workflow runtime (simulated)
│   ├── observation_monitor.py     # game-market monitor simulation (simulated)
│   ├── internship_tracker.py      # internship search reconciliation (simulated)
│   ├── media_library.py           # media workflow: drives, Blu-ray, concert tidy-up (simulated)
│   ├── requirements.txt
│   ├── test_observation_monitor.py
│   ├── test_media_library.py
│   └── test_internship_tracker.py
├── examples/                  # simulated reports with fictional data
└── incidents/                 # sanitized incident write-ups
```

## Running the demo

Requires Python 3.10+. The demo uses only the standard library.

```bash
cd demo
python observation_monitor.py      # simulated monitor run, prints structured JSON
python agent_runtime.py            # simulated workflow runs: success, safe failure, unrouted
python internship_tracker.py       # simulated tracker run: outage, date windows, Match tiers, backoff
python media_library.py            # simulated media run: drive choice, decoy playlist, failed check, tidy-up
python -m unittest -v              # run the tests (or: pip install -r requirements.txt && pytest -v)
```

The demo makes no network calls, uses no credentials, sends no real messages, and never
applies to anything.

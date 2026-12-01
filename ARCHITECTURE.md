# Architecture

> This describes the architecture of my workflows running on
> [OpenClaw](https://github.com/openclaw/openclaw), an open-source, self-hosted AI assistant
> that I did not create. OpenClaw provides the agent runtime: routing, tool execution, memory,
> scheduling, and messaging. My workflows sit on top and own validation, state, identifiers,
> and reports. Private tool schemas, prompts, configuration, and infrastructure are left out.
> The code in `demo/` is a simplified, simulated version of these patterns and is not OpenClaw
> code.

## Interactive request flow

```
User request
    ↓
Agent router
    ↓
Tool selection and execution
    ↓
Validation and structured state
    ↓
Persistence / report generation
    ↓
Delivery to the user
```

| Stage | Responsibility | Provided by |
|---|---|---|
| Agent router | Turns a natural-language request into a task: which workflow to run and with what parameters | OpenClaw |
| Tool selection and execution | Calls tools (browser, shell, data fetchers, memory) and captures their outputs | OpenClaw runs the tools; my workflows define the steps and expected outputs |
| Validation and structured state | Checks outputs against explicit rules and records each state transition | My workflows |
| Persistence / report generation | Writes validated data and renders a report from it | My workflows |
| Delivery to the user | Sends the finished report. This is the only stage that acts outside the system, and it runs last | OpenClaw's messaging, called by my workflows only after validation |

## Scheduled workflow flow

Scheduled jobs in my OpenClaw environment (such as the daily stock observer, the
game-market monitor, and the daily internship search) follow the same pattern without a live
user prompt:

```
Scheduled trigger
    ↓
Stock or market data collection
    ↓
Filtering and normalization
    ↓
Deterministic IDs and deduplication
    ↓
Analysis and alert selection
    ↓
Report validation
    ↓
Delivery
```

### Stage notes

- **Scheduled trigger**: takes a per-workflow lock first, so two overlapping runs cannot
  both write state or both send an alert.
- **Data collection**: read-only. The stock observer fetches market data. The game-market
  monitor reads selected market channels through a browser. Browser sessions are cleaned up
  and the cleanup is checked.
- **Filtering and normalization**: whitespace, case, numbers, and timestamps are put into a
  canonical form. Explicit filters (symbols, item, direction, currency, time window) are applied.
- **Deterministic IDs and deduplication**: a SHA-256 ID is computed from normalized fields
  right after normalization. Records without a valid ID are rejected here and never reach later
  stages.
- **Analysis and alert selection**: benchmark-relative moves, volume, momentum, and range for
  stocks; lowest valid price in a rolling window for the market monitor.
- **Report validation**: required fields present, data fresh (for example, not a
  non-trading day), invariants hold.
- **Delivery**: only after validation passes. A completion sentinel is written only after
  delivery succeeds.

## Tracked-state reconciliation (internship search)

The internship search keeps long-lived state rather than producing one-off reports, so it adds
a reconciliation step between collection and delivery:

```
Scheduled trigger
    ↓
Read each source within its request budget (record ok / failed / paused per source)
    ↓
Filter: internship? target location? technical role? inside the start window?
        (each hidden role keeps its reason)
    ↓
Classify: role category and Match tier (Strong / Good / Fair)
    ↓
Match to tracked roles: board job ID → normalized company + title
    ↓
Update posting state (new / still open / missed / closed / reopened)
    ↓
Write new rows best match first, within a per-run time budget
    ↓
Save → read back → compare   (report anything that didn't save; queue it for next run)
    ↓
Daily message listing only what changed, plus listings closing within 7 days
```

Rules that keep this state correct:

- **Absence needs proof.** A missed scan counts only when every source that has listed the
  role was read successfully. A role closes after two consecutive misses, so one outage or
  one flaky read never closes anything.
- **Split ownership.** The scanner owns posting state (Open / Closed / Not checked). The human
  owns the application status. Code may set *New* on a new row and *Closed* on a row still
  marked *New*. It never changes a status a person chose, and never overwrites an edited field.
- **Dates are interpreted, not string-matched.** Season names are mapped to start months by
  hemisphere before the start-window check, and roles that state no term stay visible.
- **Polite collection.** Throttled sources get a fixed request budget and spacing. After
  three refusals in a row the run stops asking that source until the next run.
- **No external action beyond the report.** The workflow never applies, submits forms, or
  contacts anyone.

### Versioning a workflow safely

When the search's target changed, the new version was built as a separate copy with its own
tracker, database, history log, and schedules. Nothing is shared with the original, whose data
was left untouched. The new version ran in **dry-run mode** (full scan, nothing written) for
review before its first live write and before any schedule was created.

## Event-driven workflow (media library)

The media-library workflow is triggered by a message and then by the download client's
completion hook, not by a schedule. The agent's part ends after the first step:

```
Link + kind + clean title from me (agent runs one command)
    ↓
Pick drive: existing show/concert folder if it has room, else first drive above the reserve,
            else refuse (counting space still owed to unfinished downloads)
    ↓
Download into a hidden staging folder on that drive (no seeding: stops on completion)
    ↓
Completion hook (code only)
    ├─ Disc folder? → choose titles (skip looping decoys) → lossless copy to a temp folder
    │                 → check every output's length → move into place → delete disc folders
    ├─ Concert?     → rename the clear main video, move the rest to extras/, add cover art
    └─ Otherwise    → nothing to do
    ↓
Status and dashboard read the recorded state; "converting" only while the job's lock is held
```

Rules that keep it safe:

- **The agent can't do damage.** It can add a link I sent and read status. Converting,
  renaming, and deleting are done only by the completion hook, never by the agent.
- **Nothing destructive until everything passed.** Outputs are staged and checked first. A
  failed check leaves the disc folders untouched and records why.
- **Never overwrite.** A rename or conversion whose target already exists is skipped.
- **Ambiguity means leave it alone.** Releases that don't match a clear rule are not renamed.

## What counts as success

**Model-generated text is not proof of success.** A model can say "Report complete!" while the
data underneath is stale, empty, or malformed. In my workflows a run counts as successful only
when it has produced:

1. **Validated state**: structured outputs that passed every validator for that workflow
2. **A report**: rendered from that validated state, not written freehand
3. **A completion record** (where appropriate): a sentinel saying the run finished, which
   stage it reached, and what it produced

If any of these is missing, the run is recorded as **failed**, and nothing is delivered.
`demo/agent_runtime.py` shows this. In the second simulated run the model-style summary
claims success, but validation fails on stale data, so the run fails safely and nothing is
delivered.

## Allowed state transitions

```
pending → running → validating → delivering → completed
   │         │           │            │
   └─────────┴───────────┴────────────┴──→ failed
```

Transitions are recorded in order. Any transition not on this diagram raises an error, so a
run cannot skip validation and jump to delivery.

## Hermes in the loop

Hermes here is [Hermes Agent](https://github.com/NousResearch/hermes-agent), an open-source
agent by Nous Research that I set up as a debugging peer. The process below is mine.

```
Workflow run fails (status = failed, no completion record)
    ↓
Hermes Agent reviews evidence: stage reached, validation errors, state snapshots
    ↓
Sanitized incident report + smallest safe repair proposal
    ↓
Human authorization
    ↓
Repair applied, tests added
    ↓
Affected workflow rerun; fix counts only when the rerun completes
```

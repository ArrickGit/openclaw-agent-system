# Application Response

**Prompt:** *"Share a link to something you've built, such as a GitHub repo, project write-up, or
hackathon entry. A small AI agent you've built tells us more than coursework."*

---

I built a set of scheduled, auditable workflows on top of OpenClaw, an open-source, self-hosted
AI assistant. OpenClaw runs the agent. I built what runs on it: a daily stock observer, a
generic game-market monitor, and a daily internship search, all designed around structured data,
deterministic identifiers, validation, and safe failure. I also set up Hermes Agent, an
open-source agent from Nous Research, to help me debug failures and verify repairs.

None of this trades: nothing places orders, and stock discoveries are labeled research
candidates. Building these workflows taught me lessons that apply to API-driven financial
infrastructure.

**Idempotency and data correctness.** Every observation gets a SHA-256 ID computed from
normalized fields, so a rerun cannot create duplicate records or repeat an alert. In onboarding
or funding flows, the same property is what stops a retried request from creating a second
account or transfer.

**Validation before state changes.** One real failure I investigated with Hermes Agent came from
classification running before every record had a valid ID. The system refused to mark the run
complete. The fix was to validate IDs at the boundary and enforce that invariant with tests, the
same discipline that keeps trading and account state consistent.

**Auditability and failure recovery.** Each run records its state transitions and writes a
completion record only after validation passes. My daily internship search merges roles from
many sources into one tracked state. It closes a role only after two successful reads miss it,
never overwrites my decisions, and fails unless every save reads back correctly. One outage
can't corrupt state, much like reconciling account records.

**Safe handling of external actions.** Delivery runs last and only after validation. The model
saying "done" is never treated as proof.

The repository includes simulated demos, tests, and a sanitized incident report.

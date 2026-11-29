"""Simulated daily internship search tracker (sanitized showcase).

SIMULATED: every company, role, location, and source below is fictional. This
module makes no network calls. It never applies to a job, submits a form, or
contacts anyone. It only finds, filters, and tracks roles.

It shows the rules used by the internship search in my OpenClaw environment
(the current Summer 2027 version):

  * One tracked role per real posting, however many sources list it
    (match on the board's job ID first, then normalized company + title)
  * Start-window filtering that reads seasons by hemisphere: a "summer"
    internship starts mid-year in the north but around December in the south
  * A Match tier (Strong / Good / Fair) for how close a role is to what I want
  * A role closes only after it is missing from a successfully read source on
    two scans in a row, so a failed or blocked source never closes anything
  * Split ownership: code sets only "New" on a new role and "Closed" on a role
    still marked "New"; statuses I set by hand are never changed
  * A per-source request budget that pauses after repeated refusals
  * A run is complete only after the saved state reads back identically
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any

MISSES_TO_CLOSE = 2
USER_STATUSES = frozenset(
    {"New", "Approved", "Applied", "Interviewing", "Offer", "Rejected", "Closed"}
)
CODE_MAY_REPLACE = frozenset({"New"})  # code may move only these statuses to "Closed"

# Month each season starts in, by hemisphere.
SEASON_START = {
    "north": {"spring": 3, "summer": 6, "fall": 9, "autumn": 9, "winter": 12},
    "south": {"autumn": 3, "winter": 6, "mid-year": 6, "spring": 9, "summer": 12},
}
TERM_RE = re.compile(r"\b(spring|summer|fall|autumn|winter|mid-year)\s*(20\d\d)\b")
YEAR_RE = re.compile(r"\b(20\d\d)\b")

MATCH_KEYWORDS = {
    "Strong": ("backend", "full stack", "full-stack", "forward deployed", "ai",
               "machine learning", "llm", "agent", "prompt"),
    "Good": ("software", "data", "cloud", "platform", "security", "mobile"),
    "Fair": ("test", "qa", "embedded", "analyst", "quant", "trading"),
}


@dataclass(frozen=True)
class Posting:
    source: str
    company: str
    title: str
    location: str
    board_job_id: str | None = None
    hemisphere: str = "north"


@dataclass(frozen=True)
class SourceScan:
    source: str
    ok: bool  # False when the source failed, timed out, or refused the request
    postings: tuple[Posting, ...] = ()


@dataclass
class TrackedRole:
    role_id: str
    company: str
    title: str
    location: str
    match: str
    posting_state: str = "open"  # "open" | "closed" (owned by code)
    misses: int = 0
    sources: set[str] = field(default_factory=set)
    board_job_ids: set[str] = field(default_factory=set)
    status: str = "New"  # owned by the human, except New -> Closed


@dataclass
class ScanDiff:
    new: list[str] = field(default_factory=list)
    closed: list[str] = field(default_factory=list)
    reopened: list[str] = field(default_factory=list)
    hidden: list[dict[str, str]] = field(default_factory=list)
    skipped_sources: list[str] = field(default_factory=list)

    def has_changes(self) -> bool:
        return bool(self.new or self.closed or self.reopened)


@dataclass(frozen=True)
class SearchConfig:
    locations: frozenset[str]
    start_year: int = 2027
    start_months: tuple[int, int] = (5, 8)  # May to August, inclusive
    role_keywords: frozenset[str] = frozenset({"intern", "internship"})


# --------------------------------------------------------------------------- #
# Normalization, identity, and classification
# --------------------------------------------------------------------------- #

def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def _name_key(company: str, title: str) -> str:
    return f"{_norm(company)}|{_norm(title)}"


def _role_id(company: str, title: str) -> str:
    return hashlib.sha256(_name_key(company, title).encode("utf-8")).hexdigest()[:16]


def match_tier(title: str) -> str | None:
    """Return Strong / Good / Fair, or None for a non-target role."""
    words = _norm(title).replace("/", " ")
    padded = f" {words} "
    for tier, keywords in MATCH_KEYWORDS.items():
        if any(f" {k} " in padded for k in keywords):
            return tier
    return None


def start_window_reason(posting: Posting, config: SearchConfig) -> str | None:
    """Hide roles whose stated term clearly falls outside the start window.

    Unclear cases (no term stated) stay visible.
    """
    title = _norm(posting.title)
    first, last = config.start_months
    term = TERM_RE.search(title)
    if term:
        season, year = term.group(1), int(term.group(2))
        month = SEASON_START.get(posting.hemisphere, SEASON_START["north"]).get(season)
        if month is None or year != config.start_year or not first <= month <= last:
            return "start_outside_window"
        return None
    years = [int(y) for y in YEAR_RE.findall(title)]
    if years and max(years) < config.start_year:
        return "start_outside_window"  # e.g. "2026 Start"
    return None


def hide_reason(posting: Posting, config: SearchConfig) -> str | None:
    if not any(k in _norm(posting.title).split() for k in config.role_keywords):
        return "not_an_internship"
    if _norm(posting.location) not in {_norm(loc) for loc in config.locations}:
        return "location_mismatch"
    if match_tier(posting.title) is None:
        return "not_a_target_role"
    return start_window_reason(posting, config)


# --------------------------------------------------------------------------- #
# Polite source access
# --------------------------------------------------------------------------- #

class SourceBudget:
    """Caps requests per run and pauses a source after repeated refusals."""

    def __init__(self, max_requests: int, max_consecutive_refusals: int = 3) -> None:
        self.max_requests = max_requests
        self.max_consecutive_refusals = max_consecutive_refusals
        self.used = 0
        self.consecutive_refusals = 0

    @property
    def paused(self) -> bool:
        return (self.used >= self.max_requests
                or self.consecutive_refusals >= self.max_consecutive_refusals)

    def allow(self) -> bool:
        if self.paused:
            return False
        self.used += 1
        return True

    def record(self, refused: bool) -> None:
        self.consecutive_refusals = self.consecutive_refusals + 1 if refused else 0


# --------------------------------------------------------------------------- #
# Tracker
# --------------------------------------------------------------------------- #

class InternshipTracker:
    def __init__(self, config: SearchConfig) -> None:
        self.config = config
        self.roles: dict[str, TrackedRole] = {}
        self._by_board_id: dict[str, str] = {}
        self._by_name: dict[str, str] = {}

    def _match(self, posting: Posting) -> TrackedRole | None:
        if posting.board_job_id and posting.board_job_id in self._by_board_id:
            return self.roles[self._by_board_id[posting.board_job_id]]
        role_id = self._by_name.get(_name_key(posting.company, posting.title))
        return self.roles.get(role_id) if role_id else None

    def _index(self, role: TrackedRole, posting: Posting) -> None:
        role.sources.add(posting.source)
        if posting.board_job_id:
            role.board_job_ids.add(posting.board_job_id)
            self._by_board_id[posting.board_job_id] = role.role_id
        self._by_name[_name_key(posting.company, posting.title)] = role.role_id

    def apply_scan(self, scans: list[SourceScan]) -> ScanDiff:
        diff = ScanDiff()
        ok_sources = {s.source for s in scans if s.ok}
        diff.skipped_sources = sorted(s.source for s in scans if not s.ok)
        seen: set[str] = set()

        for scan in scans:
            if not scan.ok:
                continue
            for posting in scan.postings:
                reason = hide_reason(posting, self.config)
                if reason:
                    diff.hidden.append({"company": posting.company, "title": posting.title,
                                        "reason": reason})
                    continue
                role = self._match(posting)
                if role is None:
                    role = TrackedRole(role_id=_role_id(posting.company, posting.title),
                                       company=posting.company, title=posting.title,
                                       location=posting.location,
                                       match=match_tier(posting.title) or "Fair")
                    self.roles[role.role_id] = role
                    diff.new.append(role.role_id)
                self._index(role, posting)
                seen.add(role.role_id)

        for role in self.roles.values():
            if role.role_id in seen:
                if role.posting_state == "closed":
                    role.posting_state = "open"
                    diff.reopened.append(role.role_id)
                role.misses = 0
                continue
            # Only count a miss when absence is proven: every source that has
            # listed this role was read successfully this scan.
            if role.posting_state == "open" and role.sources and role.sources <= ok_sources:
                role.misses += 1
                if role.misses >= MISSES_TO_CLOSE:
                    role.posting_state = "closed"
                    if role.status in CODE_MAY_REPLACE:
                        role.status = "Closed"
                    diff.closed.append(role.role_id)
        return diff

    def mark(self, role_id: str, status: str) -> None:
        """Record a human decision."""
        if status not in USER_STATUSES:
            raise ValueError(f"unknown status: {status!r}")
        self.roles[role_id].status = status

    def ordered(self) -> list[TrackedRole]:
        """Open roles, best match first."""
        rank = {"Strong": 0, "Good": 1, "Fair": 2}
        return sorted((r for r in self.roles.values() if r.posting_state == "open"),
                      key=lambda r: (rank.get(r.match, 3), _norm(r.company), _norm(r.title)))

    def snapshot(self) -> dict[str, Any]:
        return {
            rid: {"company": r.company, "title": r.title, "location": r.location,
                  "match": r.match, "posting_state": r.posting_state, "misses": r.misses,
                  "sources": sorted(r.sources), "board_job_ids": sorted(r.board_job_ids),
                  "status": r.status}
            for rid, r in sorted(self.roles.items())
        }


def save_and_verify(tracker: InternshipTracker, store: dict[str, str]) -> bool:
    """Write state to a (simulated) store, then read it back and compare.

    The daily run is only marked complete when this returns True.
    """
    expected = tracker.snapshot()
    store["tracker"] = json.dumps(expected, sort_keys=True)
    try:
        return json.loads(store["tracker"]) == expected
    except (KeyError, json.JSONDecodeError):
        return False


# --------------------------------------------------------------------------- #
# SIMULATED demo
# --------------------------------------------------------------------------- #

CONFIG = SearchConfig(locations=frozenset({"Example City North", "Example City South"}))
BOARD, LIST = "Example Job Board", "Example Internship List"


def _day(list_ok: bool, board_ok: bool, include_data_role: bool) -> list[SourceScan]:
    board = [Posting(BOARD, "Example Company A", "Backend Engineering Intern",
                     "Example City North", board_job_id="board-001")]
    if include_data_role:
        board.append(Posting(BOARD, "Example Company B", "Data Platform Intern",
                             "Example City North", board_job_id="board-002"))
    listing = [
        Posting(LIST, "Example Company A", "Backend Engineering Intern", "Example City North"),
        Posting(LIST, "Example Company C", "Winter 2027 AI Intern", "Example City South",
                hemisphere="south"),
        Posting(LIST, "Example Company D", "Summer 2027 Software Intern", "Example City South",
                hemisphere="south"),
        Posting(LIST, "Example Company E", "2026 Start Software Intern", "Example City North"),
        Posting(LIST, "Example Company F", "Marketing Intern", "Example City North"),
        Posting(LIST, "Example Company G", "Senior Engineer", "Example City North"),
        Posting(LIST, "Example Company H", "Backend Intern", "Other City"),
    ]
    return [SourceScan(BOARD, board_ok, tuple(board)), SourceScan(LIST, list_ok, tuple(listing))]


def main() -> None:
    tracker = InternshipTracker(CONFIG)
    store: dict[str, str] = {}
    days = [
        ("Day 1: both sources read", _day(True, True, True)),
        ("Day 2: job board fails; Data Platform Intern absent but NOT counted as a miss",
         _day(True, False, False)),
        ("Day 3: Data Platform Intern missing from a good read (miss 1 of 2)",
         _day(True, True, False)),
        ("Day 4: still missing (miss 2 of 2) -> closed", _day(True, True, False)),
    ]
    print("SIMULATED RUN - fictional data only; never applies or contacts anyone")
    for label, scans in days:
        diff = tracker.apply_scan(scans)
        if label.startswith("Day 1"):
            first = tracker.ordered()[0].role_id
            tracker.mark(first, "Applied")  # human decision, preserved by later scans
        print(f"\n{label}")
        print(json.dumps({"new": [tracker.roles[r].title for r in diff.new],
                          "closed": [tracker.roles[r].title for r in diff.closed],
                          "hidden": sorted({(h["title"], h["reason"]) for h in diff.hidden}),
                          "skipped_sources": diff.skipped_sources,
                          "saved_and_verified": save_and_verify(tracker, store)}, indent=2))

    print("\nOpen roles, best match first")
    for r in tracker.ordered():
        print(f"  [{r.match:6}] {r.title} at {r.company} (status: {r.status})")

    print("\nSource budget: refusals pause a source")
    budget = SourceBudget(max_requests=10)
    for attempt in range(1, 8):
        if not budget.allow():
            print(f"  request {attempt}: paused after "
                  f"{budget.consecutive_refusals} refusals in a row")
            break
        budget.record(refused=attempt >= 3)  # simulate the source refusing from request 3
        print(f"  request {attempt}: {'refused' if attempt >= 3 else 'ok'}")


if __name__ == "__main__":
    main()

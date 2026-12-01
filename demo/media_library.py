"""Simulated home media-library workflow (sanitized showcase).

SIMULATED: every title, file, drive, and size below is fictional. This module
makes no network calls, starts no downloads, and touches no files. It imitates
the decision rules my media workflow uses, so they can be read and tested.

In the real setup, OpenClaw only queues a download link that I sent it, with a
kind (movie, tv, anime, anime-movie, concert) and a clean title. Everything
after that is deterministic code:

  * Drive choice: new downloads go to the first drive that will still have a
    reserve free once everything already downloading to it finishes, except
    that a new season (or another part of the same concert) stays on the drive
    that already holds the show. If no drive has room, nothing is added.
  * Blu-ray conversion: a disc folder is copied losslessly into one file per
    title. Decoy playlists that loop one short clip are skipped. Each output
    is checked against the playlist's length, and the disc folders are deleted
    only after every output passed.
  * Concert tidy-up: the main video in a folder is renamed after the folder
    only when it is clearly the main one (at least MAIN_RATIO times bigger than
    the next video). Anything less clear-cut is left alone, and nothing is
    ever overwritten.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import PurePosixPath

GB = 1024 ** 3
RESERVE = 300 * GB          # free space every drive keeps after pending downloads
EXTRA_MIN_SECONDS = 120     # shorter playlists are menus and logos, not extras
MAIN_RATIO = 5              # the main video must be this many times bigger than the next
VIDEO_EXT = {".mkv", ".mp4", ".m2ts"}


# ---------------------------------------------------------------- drives

@dataclass(frozen=True)
class Drive:
    name: str
    free: int                       # bytes free right now
    pending: int = 0                # bytes still to arrive from unfinished downloads
    folders: frozenset[str] = frozenset()   # library folders already on this drive

    @property
    def room(self) -> int:
        return self.free - self.pending


class NoRoom(Exception):
    """Every drive would drop under the reserve. The link is not added."""


def pick_drive(drives: list[Drive], folder: str | None = None, reserve: int = RESERVE) -> Drive:
    """The drive a new download goes to.

    1. If a drive already has this folder (a new season, another concert day)
       and still has room, keep it together there.
    2. Otherwise the first drive, in fill order, with room above the reserve.
    3. Otherwise refuse: adding it would fill a drive.
    """
    if folder:
        for d in drives:
            if folder in d.folders and d.room >= reserve:
                return d
    for d in drives:
        if d.room >= reserve:
            return d
    raise NoRoom(f"every drive is under {reserve // GB} GB free once current downloads finish")


# ---------------------------------------------------------------- Blu-ray

@dataclass(frozen=True)
class Playlist:
    name: str
    clips: tuple[str, ...]          # clip files in play order
    seconds: float
    has_video: bool = True


def is_decoy(p: Playlist) -> bool:
    """A decoy plays the same short clip over and over (200 x 3 min reads as a 10-hour title).

    A real programme plays each clip once, so a playlist where at least half the
    entries repeat an earlier clip is a loop, however long it claims to be.
    """
    return len(p.clips) > 2 and len(set(p.clips)) <= len(p.clips) // 2


def choose_titles(playlists: list[Playlist]) -> tuple[Playlist, list[Playlist]]:
    """(main title, extras). Main = longest real playlist. Extras = other real
    playlists of at least EXTRA_MIN_SECONDS that share no clip with anything chosen."""
    real = [p for p in playlists if p.has_video and p.seconds > 0 and not is_decoy(p)]
    if not real:
        raise ValueError("no playable playlist")
    main = max(real, key=lambda p: p.seconds)
    extras, used = [], set(main.clips)
    for p in real:
        if p is main or p.seconds < EXTRA_MIN_SECONDS or used & set(p.clips):
            continue
        extras.append(p)
        used |= set(p.clips)
    return main, extras


def output_ok(expected_s: float, got_s: float, has_video: bool) -> bool:
    """An output passes if it has video and its length is within 2% (at least 5 s) of the playlist."""
    return has_video and abs(got_s - expected_s) <= max(5.0, expected_s * 0.02)


@dataclass
class DiscFolder:
    title: str
    playlists: list[Playlist]
    disc_dirs_present: bool = True
    outputs: list[str] = field(default_factory=list)
    log: list[str] = field(default_factory=list)


def convert_disc(disc: DiscFolder, copy) -> dict:
    """Convert one disc. `copy(playlist)` simulates the lossless copy and returns
    (seconds, has_video) of the file it wrote.

    Outputs are staged and checked first. Only when every one passes are they
    moved into place and the disc folders deleted. Any failure keeps the disc
    as it was and records why, so the run is never reported as done by mistake.
    """
    try:
        main, extras = choose_titles(disc.playlists)
    except ValueError as e:
        disc.log.append(f"failed: {e}")
        return {"title": disc.title, "status": "failed", "reason": str(e)}
    jobs = [(main, f"{disc.title}.mkv")]
    jobs += [(p, f"extras/{disc.title} - extra {i}.mkv") for i, p in enumerate(extras, 1)]
    staged = []
    for p, name in jobs:
        got, has_video = copy(p)
        if not output_ok(p.seconds, got, has_video):
            disc.log.append(f"check failed for {name}: {got:.0f}s, expected {p.seconds:.0f}s")
            return {"title": disc.title, "status": "failed", "reason": disc.log[-1],
                    "disc_kept": disc.disc_dirs_present}
        staged.append(name)
    disc.outputs = staged
    disc.disc_dirs_present = False          # deleted only now, after every check passed
    disc.log.append(f"done: {len(staged)} file(s); disc folders removed")
    return {"title": disc.title, "status": "done", "files": staged,
            "skipped_decoys": [p.name for p in disc.playlists if is_decoy(p)]}


# ---------------------------------------------------------------- concert tidy-up

def plan_tidy(files: list[tuple[str, int]], root_name: str) -> list[tuple[str, str]]:
    """files: [(relative path, size)]. Returns [(old, new)] renames.

    In each folder, a video at least MAIN_RATIO times bigger than the next one
    is the main video: it is named after its folder and the other videos move
    into extras/. A folder with no clear main video is left alone. A plan that
    would overwrite an existing file is dropped.
    """
    by_dir: dict[PurePosixPath, list[tuple[PurePosixPath, int]]] = {}
    for rel, size in files:
        p = PurePosixPath(rel)
        if p.suffix.lower() in VIDEO_EXT and "extras" not in (x.lower() for x in p.parts[:-1]):
            by_dir.setdefault(p.parent, []).append((p, size))
    taken = {PurePosixPath(rel) for rel, _ in files}
    moves: list[tuple[str, str]] = []
    for d, vids in sorted(by_dir.items()):
        vids.sort(key=lambda v: v[1], reverse=True)
        if len(vids) < 2 or vids[0][1] < MAIN_RATIO * vids[1][1]:
            continue
        main = vids[0][0]
        name = d.name if str(d) != "." else root_name
        plan = [(main, d / f"{name}{main.suffix}")] if main.stem != name else []
        plan += [(v, d / "extras" / v.name) for v, _ in vids[1:]]
        if any(new in taken for _, new in plan):
            continue
        moves += [(str(o), str(n)) for o, n in plan]
    return moves


# ---------------------------------------------------------------- demo run

def _demo() -> dict:
    drives = [Drive("drive-1", free=420 * GB, pending=150 * GB, folders=frozenset({"Example Show (2021)"})),
              Drive("drive-2", free=5000 * GB)]
    new_film = pick_drive(drives, "Example Film (2020)").name
    new_season = pick_drive(drives, "Example Show (2021)").name

    disc = DiscFolder("Example Band Live 2024 Day 1", [
        Playlist("00001", tuple(["menu_loop"] * 200), 200 * 180),         # decoy: one clip x200
        Playlist("00002", ("c1", "c2", "c3", "c4"), 2 * 3600 + 900),        # the concert
        Playlist("00003", ("c5",), 15 * 60),                                # making-of
        Playlist("00004", ("logo",), 20),                                    # studio logo
    ])
    conversion = convert_disc(disc, copy=lambda p: (p.seconds, True))

    broken = DiscFolder("Example Film (2020)", [Playlist("00010", ("f1", "f2"), 7200)])
    failed = convert_disc(broken, copy=lambda p: (p.seconds / 3, True))   # truncated copy

    tidy = plan_tidy([("Day 1/stream_main.mkv", 40 * GB), ("Day 1/opening.mkv", 2 * GB),
                      ("Day 2/a.mkv", 9 * GB), ("Day 2/b.mkv", 8 * GB)],
                     root_name="Example Band Live 2024")
    return {
        "SIMULATED": True,
        "drive_for_new_film": new_film,          # drive-1 is under the reserve once downloads finish
        "drive_for_new_season": new_season,      # also drive-2: the show's drive has no room left
        "conversion": conversion,
        "failed_conversion_keeps_disc": failed,
        "concert_tidy_plan": tidy,               # Day 2 has no clear main video, so it is left alone
    }


if __name__ == "__main__":
    print(json.dumps(_demo(), indent=2))

#!/usr/bin/env python3
"""
Sync changelog entries from recent git commit messages into the changelog file.

Usage:
    python sync_changelog.py            # update the changelog file
    python sync_changelog.py --dry-run  # only report what would be added
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

CHANGELOG = Path("CHANGES.txt")
MARKER = "Changelog entry:"
TICKET_RE = re.compile(r"GH#\d+")

BASE_DIR = Path(__file__).parent.parent


def git(*args):
    """Run a git command and return its stdout as text."""
    result = subprocess.run(
        ["git", *args], check=True, capture_output=True, text=True, encoding="utf-8", cwd=BASE_DIR,
    )
    return result.stdout


def normalize(text):
    """Collapse all whitespace so that line wrapping does not affect matching."""
    return " ".join(text.split())


def parse_entries(lines):
    """
    Split lines into entry blocks. An entry starts with a '* ' bullet at column 0
    and continues with indented lines. Any other line ends the current entry.
    Returns a list of entries, each a list of lines.
    """
    entries, current = [], None
    for line in lines:
        if line.startswith("* "):
            if current:
                entries.append(current)
            current = [line]
        elif current and line.startswith(" ") and line.strip():
            current.append(line)
        else:
            if current:
                entries.append(current)
            current = None
    if current:
        entries.append(current)
    return entries


def entries_from_commit(body):
    """Return all changelog entries found after 'Changelog entry:' markers in a commit message."""
    entries = []
    for section in body.split(MARKER)[1:]:
        entries.extend(parse_entries(section.splitlines()))
    return entries


def last_changelog_only_commit() -> str | None:
    """Return the hash of the newest commit whose only changed file is the changelog."""
    revs = git("rev-list", "HEAD", "--", str(CHANGELOG)).split()

    for commit in revs:
        files = git("show", "--pretty=format:", "--name-only", commit).strip().splitlines()
        if len(files) == 1:
            return commit
    return None

def last_changelog_commit():
    """Return the hash of the last commit that changed the changelog, or None."""
    sha = git("log", "-1", "--format=%H", "--", str(CHANGELOG)).strip()
    return sha or None


def commits_since(sha):
    """Return hashes of commits after `sha` (or all commits if sha is None), oldest first."""
    rev_range = f"{sha}..HEAD" if sha else "HEAD"
    return git("log", "--reverse", "--format=%H", rev_range).split()


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", "-n", action="store_true",
                        help="report missing entries without modifying the changelog")
    args = parser.parse_args()

    if not CHANGELOG.exists():
        sys.exit(f"Changelog file not found: {CHANGELOG}")

    lines = CHANGELOG.read_text(encoding="utf-8").splitlines()
    existing_entries = parse_entries(lines)
    existing_texts = {normalize(" ".join(e)) for e in existing_entries}

    # Map ticket -> existing entry text, to warn about possibly outdated wording.
    existing_tickets = {}
    for entry in existing_entries:
        text = normalize(" ".join(entry))
        for ticket in TICKET_RE.findall(text):
            existing_tickets.setdefault(ticket, text)

    last_sha = last_changelog_only_commit()
    new_entries = []
    seen = set()
    for sha in commits_since(last_sha):
        body = git("show", "-s", "--format=%B", sha)
        for entry in entries_from_commit(body):
            text = normalize(" ".join(entry))
            if text in existing_texts or text in seen:
                continue
            seen.add(text)
            new_entries.append((sha, entry))

    if not new_entries:
        print("Changelog is up to date. No new entries found.")
        return

    for sha, entry in new_entries:
        text = normalize(" ".join(entry))
        print(f"[{sha[:10]}] Missing entry: {text}")
        for ticket in TICKET_RE.findall(text):
            if ticket in existing_tickets and existing_tickets[ticket] != text:
                print(f"  Warning: {ticket} already appears in the changelog with different text:")
                print(f"    {existing_tickets[ticket]}")

    if args.dry_run:
        print(f"\nDry run: {len(new_entries)} entr{'y' if len(new_entries) == 1 else 'ies'} would be added.")
        return

    # Insert new entries before the first existing bullet (newest entries are usually on top).
    insert_at = next((i for i, line in enumerate(lines) if line.startswith("* ")), len(lines))
    new_lines = []
    for _, entry in new_entries:
        new_lines.extend(entry)
    lines[insert_at:insert_at] = new_lines

    CHANGELOG.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Added {len(new_entries)} entr{'y' if len(new_entries) == 1 else 'ies'} to {CHANGELOG}.")


if __name__ == "__main__":
    main()

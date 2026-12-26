"""state/released.json describes the last finished release, and state/pending.json one that has started.
Both pin the fonts and icon list, so a rerun publishes exactly the same files."""

import json
import re
from pathlib import Path

from packages import all_names, to_json

RELEASED = Path("state/released.json")
PENDING = Path("state/pending.json")
MAX_REMOVED = 50


def read(file):
	return json.loads(file.read_text()) if file.exists() else None


def write_pending(state):
	PENDING.parent.mkdir(exist_ok=True)
	PENDING.write_text(to_json(state))


def finish_pending():
	PENDING.replace(RELEASED)


def parse_version(version):
	if not re.fullmatch(r"\d+\.\d+\.\d+", version):
		raise ValueError(f'"{version}" is not a MAJOR.MINOR.PATCH version')
	return tuple(map(int, version.split(".")))


def next_version(released, source, hashes, forced=None):
	"""The version to release, or None if the output has not changed. Only `forced` can raise the major."""
	if forced:
		if parse_version(forced) <= (parse_version(released["version"]) if released else (0, 0, 0)):
			raise ValueError(f"{forced} is not newer than {released and released['version']}")
		return forced
	if not released:
		return "0.1.0"
	major, minor, patch = parse_version(released["version"])
	removed = set(all_names(released)) - set(all_names(source))
	if len(removed) > MAX_REMOVED:
		raise ValueError(f"{len(removed)} icons are gone, which looks like a mistake. To release anyway, give a version")
	if removed:
		return f"{major}.{minor + 1}.0"
	return f"{major}.{minor}.{patch + 1}" if hashes != released["hashes"] else None

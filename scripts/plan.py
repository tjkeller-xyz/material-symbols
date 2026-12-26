"""Builds and checks all 21 packages, then decides whether to release. Writes state/pending.json if so.
Usage: python scripts/plan.py [--version X.Y.Z]"""

import argparse
import os
import shutil
import tempfile

from packages import ALL_AXES, SIZES, all_names, build_all
from source import fetch_source
from state import PENDING, RELEASED, next_version, read, write_pending

def github_output(variable, text):
	if variable in os.environ:
		with open(os.environ[variable], "a") as file:
			file.write(text)


def say(line):
	print(line, flush=True)
	github_output("GITHUB_STEP_SUMMARY", line + "\n\n")


def show(names):
	return f"{len(names)}{': ' if names else ''}{' '.join(sorted(names))}"


def main():
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("--version", help="release this version even if nothing changed")
	forced = parser.parse_args().version or None

	pending = read(PENDING)
	if pending:
		if forced and forced != pending["version"]:
			raise SystemExit(f"Release {pending['version']} is unfinished. Finish it before starting {forced}")
		say(f"Resuming unfinished release {pending['version']}")
		github_output("GITHUB_OUTPUT", f"version={pending['version']}\n")
		return

	source, not_in_font = fetch_source()
	names = all_names(source)
	say("Fonts: " + ", ".join(f"{style} v{pin['version']}" for style, pin in source["fonts"].items()))
	say(f"Icons: {len(names)} ({len(source['icons'])} listed, {len(source['deprecated'])} deprecated)")
	say(f"Listed but not in the font: {show(not_in_font)}")

	hashes, sizes = {}, []
	with tempfile.TemporaryDirectory(dir=".") as out:
		for axes, result in build_all(source, "0.0.0", out):
			shutil.rmtree(result["folder"])
			hashes[axes.id] = result["hash"]
			sizes.append(result["bytes"])
	say(f"Checked {len(ALL_AXES)} packages with {len(ALL_AXES) * len(SIZES) * 2} files per icon and style: "
		f"{sum(sizes) / 1e6:.0f} MB in total, {max(sizes) / 1e6:.1f} MB at most")

	released = read(RELEASED)
	if released:
		before = set(all_names(released))
		say(f"Added: {show(set(names) - before)}")
		say(f"Removed: {show(before - set(names))}")
	version = next_version(released, source, hashes, forced)
	if version:
		write_pending({"version": version, **source, "hashes": hashes})
	say(f"Release {version}" if version else f"No change since {released['version']}, nothing to release")
	github_output("GITHUB_OUTPUT", f"version={version or ''}\n")


if __name__ == "__main__":
	main()

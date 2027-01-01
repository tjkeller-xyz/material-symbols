"""Publishes the release in state/pending.json, one package at a time. Safe to rerun.
Usage: python scripts/publish.py [--dry-run]"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from packages import ALL_AXES, build_all
from state import PENDING, finish_pending, read

REGISTRY = os.environ.get("npm_config_registry", "https://registry.npmjs.org").rstrip("/")
FIRST_WAIT = float(os.environ.get("RETRY_SECONDS", 30))
RETRIES = 6
LIVE_WAIT = float(os.environ.get("LIVE_SECONDS", 90 * 60))  # npm mostly takes 20 minutes, but has taken 55
UPLOADS = 6  # npm spends most of its time packing files, so run several at once
TEMPORARY = re.compile(r"\bE429\b|\bE5\d\d\b|ECONNRESET|ETIMEDOUT|ECONNREFUSED|EAI_AGAIN|too many requests", re.I)


def npm(*args, cwd=None, attached=True):
	"""Runs npm and returns (succeeded, error text). When attached to the terminal it can ask for 2FA."""
	if not attached:
		result = subprocess.run(["npm", *args], cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True)
		return result.returncode == 0, result.stderr
	process = subprocess.Popen(["npm", *args], cwd=cwd, stderr=subprocess.PIPE, text=True)
	errors = ""
	for line in process.stderr:
		errors += line
		sys.stderr.write(line)
	return process.wait() == 0, errors


def needs_2fa(errors):
	return "EOTP" in errors


def with_retries(what, attempt):
	for tries in range(RETRIES + 1):
		ok, errors = attempt()
		if ok:
			return
		if needs_2fa(errors) and sys.stdin.isatty() and tries < RETRIES:
			print(f"{what}: npm did not accept the 2FA, asking again", flush=True)
			continue
		if tries == RETRIES or not TEMPORARY.search(errors):
			print(errors, file=sys.stderr)
			raise SystemExit(f"{what} failed. It is safe to run this again")
		seconds = min(FIRST_WAIT * 2**tries, 900)
		print(f"{what}: trying again in {seconds:g} s", flush=True)
		time.sleep(seconds)


def look_up_package(name, version=""):
	"""What npm knows about a package or one version of it, or {} if it does not exist"""
	found = {}

	def look_up():
		nonlocal found
		try:
			with urllib.request.urlopen(f"{REGISTRY}/{name.replace('/', '%2f')}/{version}".rstrip("/"), timeout=60) as response:
				found = json.load(response)
		except urllib.error.HTTPError as error:
			return error.code == 404, f"E{error.code}"
		except OSError as error:
			return False, f"ECONNRESET {error}"
		return True, ""

	with_retries(f"Looking up {name}", look_up)
	return found


def upload(axes, folder, version, dry_run, attached):
	"""Publishes one package and deletes its folder. Returns False if npm wants 2FA and this is not attached."""
	wants_2fa = False

	def attempt():
		nonlocal wants_2fa
		# npm's own retries reuse the 2FA code, which only works once, and so hide the real error
		ok, errors = npm("publish", "--ignore-scripts", "--loglevel=error", "--fetch-retries=0", *(["--dry-run"] if dry_run else []), cwd=folder, attached=attached)
		wants_2fa = not attached and sys.stdin.isatty() and needs_2fa(errors)
		# The lookup can be out of date, and a dropped connection can hide a success
		return ok or wants_2fa or "previously published version" in errors, errors

	with_retries(f"Publishing {axes.package}@{version}", attempt)
	if wants_2fa:
		return False
	shutil.rmtree(folder)
	print(f"{axes.package}@{version} {'tried' if dry_run else 'published'}", flush=True)
	return True


def upload_all(packages, version, dry_run):
	"""Publishes several packages at once. On a terminal, one goes first by itself so npm can ask for 2FA,
	and again whenever npm stops accepting it."""
	packages = iter(packages)
	again = []
	count = 0
	ask = sys.stdin.isatty() and not dry_run

	def take():
		return again.pop() if again else next(packages, None)

	with ThreadPoolExecutor(UPLOADS) as pool:
		running = {}
		while True:
			if ask and not running:
				package = take()
				if package:
					upload(*package, version, dry_run, attached=True)
					count += 1
				ask = False
			while not ask and len(running) < UPLOADS and (package := take()):
				running[pool.submit(upload, *package, version, dry_run, attached=False)] = package
			if not running:
				return count
			for future in wait(running, return_when=FIRST_COMPLETED).done:
				package = running.pop(future)
				if future.result():
					count += 1
				else:
					again.append(package)
					ask = True


def publish_pending(dry_run=False, build_first=False, limit=None):
	"""With build_first, all packages are on disk (about 140 MB each) before npm first asks for 2FA.
	Each stays in dist/ until it is published, so a rerun does not build it again.
	Publishes at most `limit` packages, and returns how many are left."""
	pending = read(PENDING)
	if not pending:
		raise SystemExit("There is nothing to publish. Run scripts/plan.py first")
	version = pending["version"]

	todo = [axes for axes in ALL_AXES if dry_run or version not in look_up_package(axes.package).get("versions", {})]
	if len(todo) < len(ALL_AXES):
		print(f"{len(ALL_AXES) - len(todo)} packages are already published at {version}", flush=True)
	now = todo[:limit]

	def packages():
		for axes, result in build_all(pending, version, "dist", now.__contains__, pending["hashes"]):
			if result["hash"] != pending["hashes"][axes.id]:
				raise SystemExit(f"{axes.package}: the build does not match the plan for {version}")
			if build_first:
				print(f"Built {axes.id}", flush=True)
			yield axes, result["folder"]

	count = upload_all(list(packages()) if build_first else packages(), version, dry_run)
	print(f"{'Tried' if dry_run else 'Published'} {count} packages at {version}")
	return len(todo) - count


def wait_until_live(version):
	"""npm accepts an upload before people can install it. Returns the packages that are still not there at the end."""
	missing = ALL_AXES
	deadline = time.monotonic() + LIVE_WAIT
	while True:
		missing = [axes for axes in missing if not look_up_package(axes.package, version)]
		print(f"{len(ALL_AXES) - len(missing)} of {len(ALL_AXES)} packages are live at {version}", flush=True)
		if not missing or time.monotonic() >= deadline:
			return missing
		time.sleep(min(60, LIVE_WAIT / 10))


def finish(version):
	"""Ends the release once every package is live. Uploads missing ones again, once. If that does not help the
	release stays pending, so the next run tries again."""
	if wait_until_live(version):
		print("Uploading the missing packages again", flush=True)
		publish_pending()
		if missing := wait_until_live(version):
			raise SystemExit(f"npm accepted these but does not show {version}: {' '.join(axes.id for axes in missing)}")
	finish_pending()


if __name__ == "__main__":
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("--dry-run", action="store_true")
	dry_run = parser.parse_args().dry_run
	publish_pending(dry_run)
	if not dry_run:
		finish(read(PENDING)["version"])

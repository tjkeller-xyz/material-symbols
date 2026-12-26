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

from packages import build_all
from state import PENDING, finish_pending, read

REGISTRY = os.environ.get("npm_config_registry", "https://registry.npmjs.org").rstrip("/")
FIRST_WAIT = float(os.environ.get("RETRY_SECONDS", 30))
RETRIES = 6
TEMPORARY = re.compile(r"\bE429\b|\bE5\d\d\b|ECONNRESET|ETIMEDOUT|ECONNREFUSED|EAI_AGAIN|too many requests", re.I)


def npm(*args, cwd=None):
	"""Runs npm attached to the terminal, so it can ask for 2FA. Returns (succeeded, error text)."""
	process = subprocess.Popen(["npm", *args], cwd=cwd, stderr=subprocess.PIPE, text=True)
	errors = ""
	for line in process.stderr:
		errors += line
		sys.stderr.write(line)
	return process.wait() == 0, errors


def with_retries(what, attempt):
	for tries in range(RETRIES + 1):
		ok, errors = attempt()
		if ok:
			return
		if tries == RETRIES or not TEMPORARY.search(errors):
			raise SystemExit(f"{what} failed. It is safe to run this again")
		wait = min(FIRST_WAIT * 2**tries, 900)
		print(f"{what}: trying again in {wait:g} s", flush=True)
		time.sleep(wait)


def is_published(name, version):
	found = False

	def look_up():
		nonlocal found
		request = urllib.request.Request(
			f"{REGISTRY}/{name.replace('/', '%2f')}", headers={"Accept": "application/vnd.npm.install-v1+json"})
		try:
			with urllib.request.urlopen(request, timeout=60) as response:
				found = version in json.load(response)["versions"]
		except urllib.error.HTTPError as error:
			return error.code == 404, f"E{error.code}"
		except OSError as error:
			return False, f"ECONNRESET {error}"
		return True, ""

	with_retries(f"Looking up {name}", look_up)
	return found


def publish_pending(dry_run=False):
	pending = read(PENDING)
	if not pending:
		raise SystemExit("There is nothing to publish. Run scripts/plan.py first")
	version = pending["version"]

	def wanted(axes):
		if dry_run or not is_published(axes.package, version):
			return True
		print(f"{axes.package}@{version} is already published", flush=True)
		return False

	count = 0
	for axes, result in build_all(pending, version, "dist", wanted):
		if result["hash"] != pending["hashes"][axes.id]:
			raise SystemExit(f"{axes.package}: the build does not match the plan for {version}")

		def publish():
			ok, errors = npm("publish", "--ignore-scripts", "--loglevel=error", *(["--dry-run"] if dry_run else []), cwd=result["folder"])
			# The lookup can be out of date, and a dropped connection can hide a success
			return ok or "previously published version" in errors, errors

		with_retries(f"Publishing {axes.package}@{version}", publish)
		shutil.rmtree(result["folder"])
		count += 1
	print(f"{'Tried' if dry_run else 'Published'} {count} packages at {version}")


if __name__ == "__main__":
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument("--dry-run", action="store_true")
	dry_run = parser.parse_args().dry_run
	publish_pending(dry_run)
	if not dry_run:
		finish_pending()

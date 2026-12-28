"""Run by the owner after `npm login`: publishes every package for the first time, a batch each day, then sets up
trusted publishing. Safe to rerun if it stops, but after a 429 error wait 24 hours: npm limits new packages."""

import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from packages import ALL_AXES, REPO
from publish import look_up_package, npm, publish_pending, with_retries
from state import PENDING, RELEASED, finish_pending, read

WORKFLOW = "publish.yml"
DONE = Path(".cache/trusted.json")
# npm does not document its limit on new packages. It stopped us after 22, and others report about 25 in 24 hours
PER_DAY = 21
DAY = timedelta(days=1)


def created_today():
	"""When each package made in the last 24 hours was created"""
	times = [look_up_package(axes.package).get("time", {}).get("created") for axes in ALL_AXES]
	times = [datetime.fromisoformat(time) for time in times if time]
	return [time for time in times if datetime.now(timezone.utc) - time < DAY]


def stop_until(time):
	raise SystemExit(f"npm limits new packages per day. Run this again after {time.astimezone():%A %H:%M}")


def main():
	pending = read(PENDING)
	if not pending and not read(RELEASED):
		raise SystemExit("Run scripts/plan.py first")
	if not npm("whoami", attached=False)[0]:
		raise SystemExit("npm does not accept your login, which lasts about 2 hours. Run `npm login`, then this again")
	if pending:
		recent = created_today()
		if len(recent) >= PER_DAY:
			stop_until(max(recent) + DAY)
		print(f"This publishes {len(ALL_AXES)} public packages at {pending['version']}, named like {ALL_AXES[0].package}.")
		print(f"It does up to {PER_DAY - len(recent)} of them now, and the rest on later days.")
	print(f"This lets the workflow {WORKFLOW} in github.com/{REPO} publish new versions of them.")
	if input('Type "publish" to continue: ').strip() != "publish":
		raise SystemExit("Stopped, nothing was done")
	if pending:
		print("Building first, which takes a few minutes, or less if dist/ has builds from last time. npm asks for 2FA after that.", flush=True)
		if left := publish_pending(build_first=True, limit=PER_DAY - len(recent)):
			print(f"{left} packages are left.")
			stop_until(datetime.now(timezone.utc) + DAY)
		finish_pending()

	done = json.loads(DONE.read_text()) if DONE.exists() else []
	for axes in ALL_AXES:
		if axes.package in done:
			continue

		def trust():
			ok, errors = npm("trust", "github", axes.package, "--file", WORKFLOW, "--repo", REPO, "--allow-publish", "--yes")
			return ok or "E409" in errors, errors  # 409: already set up

		with_retries(f"Trust setup for {axes.package}", trust)
		done.append(axes.package)
		DONE.parent.mkdir(exist_ok=True)
		DONE.write_text(json.dumps(done))
		time.sleep(2)  # npm's advice when doing this for many packages
	print(f"""Done. Two steps are left:
1. Commit state/released.json, tag the release and push both.
2. Within 2 days, run the {WORKFLOW} workflow with dry_run off and a new version. Otherwise npm drops the trust setup.""")


if __name__ == "__main__":
	main()

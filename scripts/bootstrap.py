"""Run once by the owner after `npm login`: publishes every package for the first time, then sets up
trusted publishing. Safe to rerun if it stops, but after a 429 error wait 24 hours: npm limits new packages."""

import json
import time
from pathlib import Path

from packages import ALL_AXES, REPO
from publish import npm, publish_pending, with_retries
from state import PENDING, RELEASED, finish_pending, read

WORKFLOW = "publish.yml"
DONE = Path(".cache/trusted.json")


def main():
	pending = read(PENDING)
	if not pending and not read(RELEASED):
		raise SystemExit("Run scripts/plan.py first")
	if pending:
		print(f"This publishes {len(ALL_AXES)} public packages at {pending['version']}, named like {ALL_AXES[0].package}.")
	print(f"This lets the workflow {WORKFLOW} in github.com/{REPO} publish new versions of them.")
	if input('Type "publish" to continue: ').strip() != "publish":
		raise SystemExit("Stopped, nothing was done")
	if pending:
		print("Building first, which takes a few minutes. npm asks for 2FA after that.", flush=True)
		publish_pending(build_first=True)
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

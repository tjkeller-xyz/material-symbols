"""Compares size 48 of w400-g0-* with the latest @material-symbols/svg-400, which holds Google's own SVG files.
Compares shapes, since the same outline can be written in many ways. Reports only, never fails a release.
Usage: python scripts/compare.py"""

import json
import re
import subprocess
import tarfile
import tempfile
from pathlib import Path

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.momentsPen import MomentsPen
from fontTools.pens.recordingPen import RecordingPen
from fontTools.svgLib.path import parse_path

from packages import BY_ID, Builder
from plan import say, show
from source import STYLES, fetch_source
from state import PENDING, read

TOLERANCE = 0.5  # of 960 units: about 0.01 px in a 24 px icon


def outlines(svg):
	"""Bounding box, area and centre of each outline, all as lengths"""
	recording = RecordingPen()
	parse_path(re.search(r'<path d="([^"]*)"', svg)[1], recording)
	found, current = [], []
	for command in recording.value:
		current.append(command)
		if command[0] in ("closePath", "endPath"):
			bounds, moments = BoundsPen(None), MomentsPen()
			for name, points in current:
				getattr(bounds, name)(*points)
				getattr(moments, name)(*points)
			current = []
			if abs(moments.area) > 10:  # Google's files contain leftover specks without any ink
				centre = moments.momentX / moments.area, moments.momentY / moments.area
				found.append([*bounds.bounds, moments.area / 960, *centre])
	return found


def same_shape(ours, theirs):
	if ours == theirs:
		return True
	left = outlines(theirs)
	for outline in outlines(ours):
		match = next((other for other in left if all(abs(a - b) <= TOLERANCE for a, b in zip(outline, other))), None)
		if not match:
			return False
		left.remove(match)
	return not left


def icon(file):
	return Path(file).stem.removesuffix("-fill")


def read_svgs(folders):
	return {f"{style}/{file.name}": file.read_text() for style, folder in folders.items() for file in Path(folder).iterdir()}


def report(ours, theirs, deprecated=()):
	both = ours.keys() & theirs.keys()
	different = [file for file in both if not same_shape(ours[file], theirs[file])]
	say(f"{len(both)} files in both, {len(both) - len(different)} with the same shape, {len(different)} different")
	say(f"Icons that differ: {show({icon(file) for file in different})}")
	say(f"Icons only in svg-400: {show({icon(file) for file in theirs.keys() - ours.keys()})}")
	say(f"Listed icons only here: {show({icon(file) for file in ours.keys() - theirs.keys()} - set(deprecated))}")
	return different


def main():
	source = read(PENDING) or fetch_source()[0]
	with tempfile.TemporaryDirectory(dir=".") as folder:
		subprocess.run(["npm", "pack", "@material-symbols/svg-400", "--silent", "--pack-destination", folder], check=True, stdout=subprocess.DEVNULL)
		with tarfile.open(next(Path(folder).glob("*.tgz"))) as archive:
			archive.extractall(folder, filter="data")
		theirs = Path(folder) / "package"
		say(f"Compared with @material-symbols/svg-400@{json.loads((theirs / 'package.json').read_text())['version']}")
		builder = Builder(source)
		ours = {style: builder.build(BY_ID[f"w400-g0-{style}"], "0.0.0", folder)["folder"] / "48" for style in STYLES}
		report(read_svgs(ours), read_svgs({style: theirs / style for style in STYLES}), source["deprecated"])


if __name__ == "__main__":
	main()

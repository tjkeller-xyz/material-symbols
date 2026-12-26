"""Turns a source (see source.py) into the contents of the 84 packages."""

import hashlib
import json
import os
import shutil
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path
from typing import NamedTuple

from source import STYLES, load_font

SCOPE = "@tjkeller"
REPO = "tjkeller-xyz/material-symbols"
MAX_BYTES = 150_000_000  # jsDelivr's limit
LICENSE = Path(__file__).parent.parent / "LICENSE"


class Axes(NamedTuple):
	weight: int
	grade: int
	size: int

	@property
	def id(self):
		return f"w{self.weight}-g{'n' if self.grade < 0 else ''}{abs(self.grade)}-o{self.size}"

	@property
	def package(self):
		return f"{SCOPE}/material-symbols-{self.id}"


ALL_AXES = [Axes(*axes) for axes in product(range(100, 800, 100), (-25, 0, 200), (20, 24, 40, 48))]
BY_ID = {axes.id: axes for axes in ALL_AXES}


def all_names(source):
	return sorted([*source["icons"], *source["deprecated"]])


def svg(path, size):
	return f'<svg xmlns="http://www.w3.org/2000/svg" height="{size}" viewBox="0 -960 960 960" width="{size}"><path d="{path}"/></svg>'


def to_json(value):
	return json.dumps(value, indent="\t") + "\n"


def manifest(source, axes):
	return {
		"weight": axes.weight,
		"grade": axes.grade,
		"opticalSize": axes.size,
		"fonts": source["fonts"],
		"icons": source["icons"],
		"deprecated": source["deprecated"],
	}


def package_json(axes, version):
	return {
		"name": axes.package,
		"version": version,
		"description": f"Material Symbols SVGs: weight {axes.weight}, grade {axes.grade}, optical size {axes.size}",
		"license": "Apache-2.0",
		"repository": {"type": "git", "url": f"git+https://github.com/{REPO}.git"},
		"keywords": ["material-symbols", "material-design", "icons", "svg"],
		"publishConfig": {"access": "public"},
	}


def readme(source, axes):
	rows = "\n".join(
		f"| `{name}` | {f'`{replacement}`' if replacement else 'none known'} |"
		for name, replacement in source["deprecated"].items()
	)
	return f"""# {axes.package}

Static SVGs of [Material Symbols](https://fonts.google.com/icons) at weight {axes.weight}, grade {axes.grade}
and optical size {axes.size}, in the outlined, rounded and sharp styles.

```sh
npm install {axes.package}
```

- `{axes.package}/outlined/home.svg`
- `{axes.package}/outlined/home-fill.svg` (filled)

Other weights, grades and optical sizes are separate packages with the same layout.
Grade -25 is written `gn25`, as in `{axes._replace(grade=-25).package}`.

`manifest.json` lists the font versions, Google's version of each icon and the deprecated names.

## Deprecated names

Google's font still has these {len(source["deprecated"])} names, but Google does not list them as Material Symbols.
They work here, but may be removed in a later minor release. Where a replacement is given, it is the same drawing.

| Deprecated | Use instead |
|---|---|
{rows}

## License

The icons are by Google and licensed under the Apache License 2.0. The SVGs are generated from the
[Material Symbols fonts](https://github.com/google/material-design-icons) on Google Fonts. They are not Google's own SVG files,
but are made to look the same. The package layout follows
[marella/material-symbols](https://github.com/marella/material-symbols). This is not a Google product.
"""


class Builder:
	def __init__(self, source):
		self.source = source
		self.names = all_names(source)
		self.fonts = {style: load_font(source["fonts"][style]) for style in STYLES}

	def build(self, axes, version, out):
		"""Writes one package to <out>/<id> and returns its path, size and SVG hash"""
		folder = Path(out) / axes.id
		shutil.rmtree(folder, ignore_errors=True)
		# Only SVGs count towards the hash, so a new font version alone is not a change
		digest = hashlib.sha256()
		for style in STYLES:
			(folder / style).mkdir(parents=True)
			for fill in (0, 1):
				paths = self.fonts[style].paths(self.names, *axes, fill)
				for name, path in zip(self.names, paths, strict=True):
					file = f"{style}/{name}{'-fill' if fill else ''}.svg"
					text = svg(path, axes.size)
					(folder / file).write_text(text)
					digest.update(f"{file}\0{text}\0".encode())
		shutil.copyfile(LICENSE, folder / "LICENSE")
		(folder / "README.md").write_text(readme(self.source, axes))
		(folder / "manifest.json").write_text(to_json(manifest(self.source, axes)))
		(folder / "package.json").write_text(to_json(package_json(axes, version)))
		return {"folder": folder, "bytes": self.check(folder), "hash": digest.hexdigest()}

	def check(self, folder):
		"""Checks what is on disk, not what build() meant to write"""
		expected = {name + ending for name in self.names for ending in (".svg", "-fill.svg")}
		for style in STYLES:
			if {file.name for file in (folder / style).iterdir()} != expected:
				raise ValueError(f"{folder}/{style} does not have exactly two files per icon")
		size = sum(file.stat().st_size for file in folder.rglob("*") if file.is_file())
		if size >= MAX_BYTES:
			raise ValueError(f"{folder} has {size} bytes, over the {MAX_BYTES} limit")
		return size


worker_builder = None


def _start_worker(source):
	global worker_builder
	worker_builder = Builder(source)


def _build(axes, version, out):
	return worker_builder.build(axes, version, out)


def build_all(source, version, out, wanted=lambda axes: True):
	"""Yields (axes, result) in order, building a few packages ahead to save time but not fill the disk.
	The caller deletes result["folder"] when done with it."""
	workers = os.cpu_count() or 1
	waiting = [axes for axes in ALL_AXES if wanted(axes)]
	with ProcessPoolExecutor(workers, initializer=_start_worker, initargs=(source,)) as pool:
		building = []
		try:
			while waiting or building:
				while waiting and len(building) < workers + 1:
					axes = waiting.pop(0)
					building.append((axes, pool.submit(_build, axes, version, out)))
				axes, future = building.pop(0)
				yield axes, future.result()
		finally:
			pool.shutdown(cancel_futures=True)

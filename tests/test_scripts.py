import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))

from compare import same_shape
from font import PathPen
from packages import ALL_AXES, BY_ID, svg
from source import FAMILIES, parse_css, parse_metadata
from state import next_version


def source(*icons, deprecated=()):
	return {"icons": dict.fromkeys(icons, 1), "deprecated": dict.fromkeys(deprecated)}


def draw(*segments):
	pen = PathPen(None)
	for name, *points in segments:
		getattr(pen, name)(*points)
	return pen.path()


class Packages(unittest.TestCase):
	def test_ids(self):
		self.assertEqual(len(BY_ID), 63)
		self.assertEqual(ALL_AXES[0].id, "w100-gn25-outlined")
		self.assertEqual(BY_ID["w400-g0-sharp"].package, "@tjkeller/material-symbols-w400-g0-sharp")


class Versions(unittest.TestCase):
	released = {"version": "0.3.4", **source("a", "b", deprecated=["old"]), "hashes": {"x": "1"}}

	def test_first(self):
		self.assertEqual(next_version(None, source("a"), {}), "0.1.0")

	def test_no_change(self):
		self.assertIsNone(next_version(self.released, source("a", "b", deprecated=["old"]), {"x": "1"}))

	def test_listed_icon_becoming_deprecated_is_no_change(self):
		self.assertIsNone(next_version(self.released, source("a", deprecated=["b", "old"]), {"x": "1"}))

	def test_patch(self):
		self.assertEqual(next_version(self.released, source("a", "b", "c", deprecated=["old"]), {"x": "2"}), "0.3.5")

	def test_minor(self):
		self.assertEqual(next_version(self.released, source("a", "b"), {"x": "2"}), "0.4.0")

	def test_forced(self):
		self.assertEqual(next_version(self.released, source("a", "b", deprecated=["old"]), {"x": "1"}, "1.0.0"), "1.0.0")
		for bad in ("0.3.4", "0.3.3", "v1", "1.0"):
			with self.assertRaises(ValueError):
				next_version(self.released, source("a"), {}, bad)

	def test_mass_removal_needs_a_person(self):
		released = {"version": "0.1.0", **source(*map(str, range(100))), "hashes": {}}
		with self.assertRaises(ValueError):
			next_version(released, source("1"), {})


class Paths(unittest.TestCase):
	def test_compact_commands(self):
		self.assertEqual(draw(("moveTo", (10, 20)), ("lineTo", (30, 20)), ("lineTo", (30, 0.5)), ("closePath",)), "M10-20h20v19.5Z")

	def test_smooth_curves(self):
		path = draw(("moveTo", (0, 0)), ("qCurveTo", (10, 0), (10, 10)), ("qCurveTo", (10, 20), (20, 20)), ("closePath",))
		self.assertEqual(path, "M0 0q10 0 10-10t10-10Z")

	def test_rounding_does_not_add_up(self):
		steps = [("lineTo", (i / 3, i / 3)) for i in range(1, 301)]
		square = draw(("moveTo", (0, 0)), *steps, ("lineTo", (100, 0)), ("closePath",))
		self.assertTrue(square.endswith("v100Z"), square[-20:])


class Shapes(unittest.TestCase):
	def test_same_outline_written_differently(self):
		self.assertTrue(same_shape(svg("M0 0h100v100h-100Z", 24), svg("M100 100H0V0L100 0Z", 24)))

	def test_different_outline(self):
		self.assertFalse(same_shape(svg("M0 0h100v100h-100Z", 24), svg("M0 0h100v104h-100Z", 24)))
		self.assertFalse(same_shape(svg("M0 0h100v100h-100Z", 24), svg("M0 0h100v100h-100ZM20 20h50v50h-50Z", 24)))


class GoogleFormats(unittest.TestCase):
	def metadata(self, **changes):
		icons = [{"name": f"icon_{i}", "version": 1, "unsupported_families": ["Material Icons"]} for i in range(3000)]
		icons.append({"name": "classic", "version": 1, "unsupported_families": list(FAMILIES.values())})
		return ")]}'\n" + json.dumps({"families": list(FAMILIES.values()), "icons": icons, **changes})

	def test_metadata(self):
		icons = parse_metadata(self.metadata())
		self.assertEqual(len(icons), 3000)
		self.assertNotIn("classic", icons)

	def test_metadata_changes_fail(self):
		for text in ("{}", self.metadata(icons=[]), self.metadata(families=[])):
			with self.assertRaises(ValueError):
				parse_metadata(text)

	def test_css(self):
		face = "@font-face { src: url(https://fonts.gstatic.com/s/materialsymbolsoutlined/v391/abc.woff2) format('woff2'); }"
		self.assertEqual(parse_css(face)["version"], 391)
		for text in ("", face * 2, face.replace("woff2", "ttf")):
			with self.assertRaises(ValueError):
				parse_css(text)


if __name__ == "__main__":
	unittest.main()

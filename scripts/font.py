"""Draws SVG paths from one Material Symbols variable font."""

import hashlib
from io import BytesIO

from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont
from fontTools.varLib.models import normalizeLocation, piecewiseLinearMap

DECIMALS = 2  # what Google uses in its own SVGs


class PathPen(BasePen):
	"""Writes compact relative SVG path data. Rounds positions, not steps, so errors do not add up."""

	SCALE = 10**DECIMALS

	def __init__(self, glyph_set):
		super().__init__(glyph_set)
		self.out = []
		self.command = None
		self.at = self.start = (0, 0)
		self.control = None

	def _round(self, point):
		return round(point[0] * self.SCALE), round(-point[1] * self.SCALE)

	def _add(self, command, *numbers):
		texts = []
		for number in numbers:
			whole, part = divmod(abs(number), self.SCALE)
			text = str(whole or "") + (f".{part:0{DECIMALS}d}".rstrip("0") if part else "")
			texts.append(("-" if number < 0 else "") + (text or "0"))
		if command != self.command:
			self.out.append(command)
			self.command = command
			previous = None
		else:
			previous = self.out[-1]
		for text in texts:
			if previous is not None and text[0] != "-" and not (text[0] == "." and "." in previous):
				self.out.append(" ")
			self.out.append(text)
			previous = text

	def _moveTo(self, point):
		x, y = self._round(point)
		self._add("m" if self.out else "M", x - self.at[0], y - self.at[1])
		self.at = self.start = (x, y)
		self.control = None

	def _lineTo(self, point):
		x, y = self._round(point)
		dx, dy = x - self.at[0], y - self.at[1]
		if dx and dy:
			self._add("l", dx, dy)
		elif dx:
			self._add("h", dx)
		elif dy:
			self._add("v", dy)
		self.at = (x, y)
		self.control = None

	def _qCurveToOne(self, control, point):
		cx, cy = self._round(control)
		x, y = self._round(point)
		ax, ay = self.at
		if self.control and (cx, cy) == (2 * ax - self.control[0], 2 * ay - self.control[1]):
			self._add("t", x - ax, y - ay)
		else:
			self._add("q", cx - ax, cy - ay, x - ax, y - ay)
		self.at = (x, y)
		self.control = (cx, cy)

	def _curveToOne(self, *points):
		raise ValueError("Expected a font with quadratic curves only")

	def _closePath(self):
		self._add("Z")
		self.at = self.start
		self.control = None

	def path(self):
		return "".join(self.out)


class SymbolFont:
	def __init__(self, data):
		self.font = TTFont(BytesIO(data))
		if self.font["head"].unitsPerEm != 960:
			raise ValueError("The font no longer has 960 units per em")
		axes = {axis.axisTag: (axis.minValue, axis.defaultValue, axis.maxValue) for axis in self.font["fvar"].axes}
		if set(axes) != {"FILL", "GRAD", "opsz", "wght"}:
			raise ValueError(f"The font has unexpected axes: {sorted(axes)}")
		self.axes = axes
		self.glyphs = self._read_names()

	def _read_names(self):
		"""Icon name -> glyph. Icons are ligatures of their own name, in upper and lower case."""
		characters = {}
		for code, glyph in self.font.getBestCmap().items():
			characters.setdefault(glyph, chr(code).lower())
		names = {}
		for lookup in self.font["GSUB"].table.LookupList.Lookup:
			for table in lookup.SubTable:
				table = getattr(table, "ExtSubTable", table)
				for first, ligatures in getattr(table, "ligatures", {}).items():
					for ligature in ligatures:
						name = "".join(characters[glyph] for glyph in [first, *ligature.Component])
						if names.setdefault(name, ligature.LigGlyph) != ligature.LigGlyph:
							raise ValueError(f"The font has two glyphs called {name}")
		return names

	def _normalize(self, location):
		normalized = normalizeLocation(location, self.axes)
		maps = self.font["avar"].segments if "avar" in self.font else {}
		return {tag: piecewiseLinearMap(value, maps.get(tag) or {}) for tag, value in normalized.items()}

	def _substitutions(self, location):
		"""Glyphs the font swaps at this location, such as home -> home.fill"""
		table = self.font["GSUB"].table
		variations = getattr(table, "FeatureVariations", None)
		normalized = self._normalize(location)
		tags = [axis.axisTag for axis in self.font["fvar"].axes]
		swaps = {}
		for record in variations.FeatureVariationRecord if variations else []:
			conditions = record.ConditionSet.ConditionTable if record.ConditionSet else []
			if not all(c.FilterRangeMinValue <= normalized[tags[c.AxisIndex]] <= c.FilterRangeMaxValue for c in conditions):
				continue
			for replaced in record.FeatureTableSubstitution.SubstitutionRecord:
				for index in replaced.Feature.LookupListIndex:
					for subtable in table.LookupList.Lookup[index].SubTable:
						swaps.update(getattr(getattr(subtable, "ExtSubTable", subtable), "mapping", {}))
			break  # only the first matching record applies
		return swaps

	def paths(self, names, weight, grade, size, fill):
		"""Yields SVG path data for each name"""
		location = {"wght": weight, "GRAD": grade, "opsz": size, "FILL": fill}
		swaps = self._substitutions(location)
		glyph_set = self.font.getGlyphSet(location=location)
		drawn = {}
		for name in names:
			glyph = self.glyphs[name]
			if glyph not in drawn:
				pen = PathPen(glyph_set)
				glyph_set[swaps.get(glyph, glyph)].draw(pen)
				drawn[glyph] = pen.path()
				if not drawn[glyph]:
					raise ValueError(f"{name} is empty")
			yield drawn[glyph]

	def signature(self, name):
		"""Equal for two icons only if they have the same outline at every setting"""
		digest = hashlib.sha256()
		swaps = self._substitutions({"FILL": 1})
		glyph = self.glyphs[name]
		for part in (glyph, swaps.get(glyph, glyph)):
			digest.update(self.font["glyf"][part].compile(self.font["glyf"]))
			for variation in self.font["gvar"].variations.get(part, []):
				digest.update(repr((sorted(variation.axes.items()), variation.coordinates)).encode())
		return digest.digest()

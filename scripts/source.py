"""Fetches Google's live fonts and icon list."""

import hashlib
import json
import re
import urllib.request
from pathlib import Path

from font import SymbolFont

STYLES = ("outlined", "rounded", "sharp")
FAMILIES = {style: f"Material Symbols {style.capitalize()}" for style in STYLES}
METADATA_URL = "https://fonts.google.com/metadata/icons?key=material_symbols&incomplete=true"
CSS_URL = "https://fonts.googleapis.com/css2?family={}:opsz,wght,FILL,GRAD@20..48,100..700,0..1,-50..200"
# Google Fonts picks the font format by browser. Without a current one it sends static fonts.
BROWSER = "Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0"
FONT_CACHE = Path(".cache/fonts")


def fetch(url):
	request = urllib.request.Request(url, headers={"User-Agent": BROWSER})
	with urllib.request.urlopen(request, timeout=120) as response:
		return response.read()


def parse_metadata(text):
	"""Returns {icon: version}. The endpoint is undocumented, so any change of shape is an error."""
	prefix = ")]}'"
	if not text.startswith(prefix):
		raise ValueError("Metadata: the expected )]}' prefix is missing")
	data = json.loads(text[len(prefix):])
	families = set(FAMILIES.values())
	if not families <= set(data["families"]):
		raise ValueError("Metadata: a Material Symbols family is gone")
	icons = {}
	for icon in data["icons"]:
		name, version = icon["name"], icon["version"]
		if not re.fullmatch(r"[a-z0-9_]+", name) or not isinstance(version, int):
			raise ValueError(f"Metadata: unexpected icon {name!r}, version {version!r}")
		missing = families & set(icon["unsupported_families"])
		if not missing:
			icons[name] = version
		elif missing != families:
			raise ValueError(f"Metadata: {name} is missing only from {sorted(missing)}")
	if len(icons) < 3000:
		raise ValueError(f"Metadata: only {len(icons)} Material Symbols are listed")
	return dict(sorted(icons.items()))


def parse_css(text):
	"""Returns the font URL and its version"""
	urls = re.findall(r"url\((https://fonts\.gstatic\.com/s/[a-z]+/v(\d+)/[^)]+\.woff2)\)", text)
	if len(urls) != 1 or text.count("@font-face") != 1:
		raise ValueError(f"Google Fonts CSS: expected one woff2 font, found {len(urls)}")
	return {"version": int(urls[0][1]), "url": urls[0][0]}


def load_font(pin):
	"""Loads a font by URL. If the pin has a hash, the file must match it."""
	cached = FONT_CACHE / hashlib.sha256(pin["url"].encode()).hexdigest()
	data = cached.read_bytes() if cached.exists() else fetch(pin["url"])
	digest = hashlib.sha256(data).hexdigest()
	if pin.setdefault("sha256", digest) != digest:
		raise ValueError(f"{pin['url']} has changed since this release started")
	if not cached.exists():
		FONT_CACHE.mkdir(parents=True, exist_ok=True)
		cached.write_bytes(data)
	return SymbolFont(data)


def find_replacements(fonts, listed, old_names):
	"""Old name -> listed name with the same outline in every style and at every setting, or None"""
	def by_outline(names):
		return {name: tuple(font.signature(name) for font in fonts) for name in names}

	current = {}
	for name, outline in by_outline(listed).items():
		current.setdefault(outline, name)
	return {name: current.get(outline) for name, outline in by_outline(old_names).items()}


def fetch_source():
	"""Everything a release is made from, as plain data: font versions, icons and deprecated names"""
	listed = parse_metadata(fetch(METADATA_URL).decode())
	pins = {style: parse_css(fetch(CSS_URL.format(family.replace(" ", "+"))).decode()) for style, family in FAMILIES.items()}
	fonts = [load_font(pin) for pin in pins.values()]
	names = set(fonts[0].glyphs)
	if any(set(font.glyphs) != names for font in fonts):
		raise ValueError("The three styles have different icons. Google may be in the middle of an update")
	icons = {name: version for name, version in listed.items() if name in names}
	return {
		"fonts": pins,
		"icons": icons,
		"deprecated": find_replacements(fonts, icons, sorted(names - set(listed))),
	}, sorted(set(listed) - names)

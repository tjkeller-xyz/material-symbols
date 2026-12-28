"""Builds packages into dist/ for a look at the output. Publishes nothing.
Usage: python scripts/build.py w400-g0-outlined [more ids]"""

import sys

from packages import BY_ID, Builder
from source import fetch_source

if len(sys.argv) < 2 or not set(sys.argv[1:]) <= set(BY_ID):
	sys.exit(__doc__)
source, _ = fetch_source()
builder = Builder(source)
for name in sys.argv[1:]:
	result = builder.build(BY_ID[name], "0.0.0", "dist")
	print(f"{result['folder']}: {result['bytes'] / 1e6:.1f} MB, SVG hash {result['hash']}")

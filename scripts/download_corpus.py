"""Download the papers in the manifest, after checking each arXiv id against its real title."""

import json
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

MANIFEST = Path("data/corpus_manifest.json")
OUT_DIR = Path("data/corpus")
ATOM = {"a": "http://www.w3.org/2005/Atom"}


def arxiv_titles(ids: list) -> dict:
	"""Ask arXiv for the title of every id in one request."""
	query = urllib.parse.urlencode({"id_list": ",".join(ids), "max_results": len(ids)})
	url = f"https://export.arxiv.org/api/query?{query}"
	with urllib.request.urlopen(url, timeout=60) as response:
		root = ET.fromstring(response.read())
	titles = {}
	for entry in root.findall("a:entry", ATOM):
		# The id is a URL such as http://arxiv.org/abs/1809.00219v2
		aid = entry.findtext("a:id", "", ATOM).rsplit("/", 1)[-1].split("v")[0]
		titles[aid] = " ".join(entry.findtext("a:title", "", ATOM).split())
	return titles


def wrong_ids(manifest: list, actual: dict) -> list:
	"""Describe every manifest entry whose title is not the one arXiv has for its id."""
	return [
		f"{p['arxiv_id']}: expected {p['title']!r}, arXiv has {actual.get(p['arxiv_id'])!r}"
		for p in manifest
		if actual.get(p["arxiv_id"], "").lower() != p["title"].lower()
	]


def main():
	manifest = json.loads(MANIFEST.read_text())
	wrong = wrong_ids(manifest, arxiv_titles([p["arxiv_id"] for p in manifest]))
	if wrong:
		sys.exit("Fix data/corpus_manifest.json first:\n" + "\n".join(wrong))

	OUT_DIR.mkdir(parents=True, exist_ok=True)
	for item in manifest:
		aid = item["arxiv_id"]
		out = OUT_DIR / f"{aid}.pdf"
		if out.exists():
			print(f"already have {aid}")
			continue
		print(f"downloading {aid} - {item['title']}")
		partial = out.with_suffix(".part")
		urllib.request.urlretrieve(f"https://arxiv.org/pdf/{aid}", partial)
		partial.rename(out)  # an interrupted download never looks complete
		time.sleep(3)  # respect arXiv rate limits

	listed = {p["arxiv_id"] for p in manifest}
	extra = sorted(p.name for p in OUT_DIR.glob("*.pdf") if p.stem not in listed)
	if extra:
		print(f"not in the manifest, but will be ingested: {', '.join(extra)}")
	print(f"Corpus ready: {len(list(OUT_DIR.glob('*.pdf')))} PDFs in {OUT_DIR}")


if __name__ == "__main__":
	main()

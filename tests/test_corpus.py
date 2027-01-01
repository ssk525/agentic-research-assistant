import csv
import json
from pathlib import Path

from scripts.download_corpus import wrong_ids

MANIFEST = json.loads(Path("data/corpus_manifest.json").read_text())


def test_manifest_has_fifteen_different_papers():
	assert len({p["arxiv_id"] for p in MANIFEST}) == len(MANIFEST) == 15


def test_every_fact_cites_the_manifest_id_of_its_paper():
	ids = {p["name"]: p["arxiv_id"] for p in MANIFEST}
	with open("data/facts.csv") as f:
		for row in csv.DictReader(f):
			assert row["source"] == f"arxiv:{ids[row['entity']]}"


def test_an_id_that_belongs_to_another_paper_is_reported():
	# This id was listed as SwinIR before the manifest was corrected.
	manifest = [{"arxiv_id": "2010.01073", "title": "SwinIR: Image Restoration Using Swin Transformer"}]
	actual = {"2010.01073": "Efficient Image Super-Resolution Using Pixel Attention"}
	assert "Pixel Attention" in wrong_ids(manifest, actual)[0]
	assert wrong_ids(manifest, {"2010.01073": manifest[0]["title"]}) == []

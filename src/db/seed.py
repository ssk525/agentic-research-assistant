import csv

from sqlalchemy.orm import Session

from src.db.models import engine, init_db, Fact


def seed(csv_path: str = "data/facts.csv"):
	"""Replace the contents of the facts table with the CSV, so a second run adds no duplicates."""
	init_db()
	with Session(engine) as s, open(csv_path) as f:
		s.query(Fact).delete()
		reader = csv.DictReader(f)
		for row in reader:
			s.add(Fact(**row))
		s.commit()
	print("Seed complete.")


if __name__ == "__main__":
	seed()

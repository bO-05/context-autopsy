"""Print the headline event count from the summary ledger."""
import csv

with open("data/events_summary.csv") as fh:
    rows = list(csv.DictReader(fh))
total = [r for r in rows if r["station"] == "total"][0]["events"]
print(f"March 2026 events: {total}")

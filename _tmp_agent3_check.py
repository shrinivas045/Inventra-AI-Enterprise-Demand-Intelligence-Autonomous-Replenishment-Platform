import json, csv
from pathlib import Path

base = Path("data/curated/agents")
files = sorted(base.rglob("*agent3*"))
print("Found:", [str(f) for f in files])
rows = []
for f in files:
    if f.suffix == ".json" and "metadata" not in f.name:
        data = json.loads(f.read_text(encoding="utf-8"))
        if isinstance(data, list):
            rows = data
        elif isinstance(data, dict):
            for k in ("rows", "data", "records", "results"):
                if k in data and isinstance(data[k], list):
                    rows = data[k]
                    break
            else:
                rows = [data]
        print("Using:", f)
        break
    elif f.suffix == ".csv":
        with f.open(encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        print("Using:", f)
        break

positive = []
for r in rows:
    try:
        rq = float(r.get("reorder_quantity", 0) or 0)
    except Exception:
        rq = 0
    if rq > 0:
        positive.append(r)

print(f"agent3 rows with reorder_quantity > 0: {len(positive)}")
for r in positive:
    print(
        f"product_id={r.get('product_id')} store_id={r.get('store_id')} "
        f"reorder_quantity={r.get('reorder_quantity')} urgency={r.get('urgency')}"
    )

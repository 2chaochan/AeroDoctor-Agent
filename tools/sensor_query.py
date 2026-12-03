"""Only catalogued CSV traces; no arbitrary file paths or cross-case model queries."""
import csv
import json
import math

class SensorCatalog:
    def __init__(self, root):
        self.root=root
        self.catalog=json.loads((root/"data/processed/case_registry.json").read_text(encoding="utf-8"))

    def case(self, case_id):
        if case_id not in self.catalog["cases"]:raise ValueError("Unknown case ID")
        return self.catalog["cases"][case_id]

    def record(self, ref):
        if ref not in self.catalog["records"]:raise ValueError("Unknown data reference")
        return self.catalog["records"][ref]

    def load(self, ref, channels, start=0, end=1000000):
        record=self.record(ref)
        path=(self.root/record["path"]).resolve()
        allowed=(self.root/"data/processed/sensors").resolve()
        if not path.is_relative_to(allowed):raise ValueError("Sensor path outside catalog directory")
        if not channels or len(set(channels))!=len(channels):raise ValueError("Empty or duplicate channels")
        if start>=end:raise ValueError("Invalid sample window")
        with path.open(encoding="utf-8",newline="") as f:
            reader=csv.DictReader(f)
            if not set(channels).issubset(reader.fieldnames or []):raise ValueError("Unavailable sensor channel")
            rows=[]
            for i,row in enumerate(reader):
                if i>=end:break
                if i<start:continue
                parsed={}
                for channel in channels:
                    try:value=float(row[channel])
                    except (ValueError,TypeError):value=float("nan")
                    parsed[channel]=value if math.isfinite(value) else None
                rows.append(parsed)
        return rows

"""Deterministic exploratory trends; thresholds never represent aircraft limits."""
from statistics import fmean

def summarize(rows, profile):
    if not rows:raise ValueError("No sensor samples")
    channels=list(rows[0]);stats={}
    for channel in channels:
        values=[r[channel] for r in rows if r[channel] is not None]
        stats[channel]={"count":len(values),"missing_fraction":1-len(values)/len(rows),
                        "mean":fmean(values) if values else None}
    qualified=[r for r in rows if all(r.get(c) is not None for c in profile["channels"])
               and r["E1 RPM"]>=1800 and r["IAS"]>=50]
    valid=len(qualified)>=profile["minimum_samples"] and all(
        s["missing_fraction"]<=profile["max_missing_fraction"] for s in stats.values())
    delta=None
    first_mean=last_mean=None
    if valid:
        n=max(1,len(qualified)//3)
        first_mean=fmean(r["E1 OilT"] for r in qualified[:n])
        last_mean=fmean(r["E1 OilT"] for r in qualified[-n:])
        delta=last_mean-first_mean
    return {"samples":len(rows),"qualified_samples":len(qualified),"valid":valid,"channels":stats,
            "oil_temperature_delta":delta,"statistical_flag":delta>profile["relative_rise"] if valid else None,
            "oil_temperature_first_third_mean":first_mean,"oil_temperature_last_third_mean":last_mean,
            "oil_temperature_delta_definition":"Last-third mean OilT minus first-third mean OilT among qualified samples. NOT mean OilT minus OAT.",
            "profile":profile["profile"],"threshold":profile["relative_rise"],
            "limitation":profile["threshold_meaning"],
            "selection":"Samples with RPM >= 1800 and IAS >= 50 in dataset/native units; exploratory only."}

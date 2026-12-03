"""Configured descriptive statistics, never a rule mapping observations to a failed part."""
import operator
from statistics import fmean, pstdev


def thirds_delta(values):
    n=max(1,len(values)//3)
    first=fmean(values[:n]);last=fmean(values[-n:])
    return {"value":last-first,"first_third_mean":first,"last_third_mean":last,
            "definition":"Last-third mean minus first-third mean of the selected channel among qualified samples; not a difference between different channels."}


def coefficient_of_variation(values):
    mean=fmean(values);std=pstdev(values)
    return {"value":std/abs(mean) if mean else None,"mean":mean,"standard_deviation":std,
            "definition":"Population standard deviation divided by absolute mean of the selected channel among qualified samples; dimensionless, not an overspeed limit."}


STATISTICS={"thirds_delta":thirds_delta,"coefficient_of_variation":coefficient_of_variation}
DIRECTIONS={"above":operator.gt,"below":operator.lt}


def summarize(rows,profile):
    if not rows:raise ValueError("No sensor samples")
    stats={}
    for channel in rows[0]:
        values=[r[channel] for r in rows if r[channel] is not None]
        stats[channel]={"count":len(values),"missing_fraction":1-len(values)/len(rows),
                        "mean":fmean(values) if values else None}
    selection=profile["selection"]
    qualified=[r for r in rows if all(r.get(c) is not None for c in profile["channels"])
               and all(bounds.get("min",float("-inf"))<=r[c]<=bounds.get("max",float("inf"))
                       for c,bounds in selection.items())]
    valid=len(qualified)>=profile["minimum_samples"] and all(
        s["missing_fraction"]<=profile["max_missing_fraction"] for s in stats.values())
    metric=profile["metric"]
    result=STATISTICS[metric["statistic"]]([r[metric["channel"]] for r in qualified]) if valid else {"value":None}
    value=result["value"]
    valid=valid and value is not None
    summary={"samples":len(rows),"qualified_samples":len(qualified),"valid":valid,"channels":stats,
        "metric":{**metric,**result},metric["key"]:value,
        "statistical_flag":DIRECTIONS[metric["direction"]](value,metric["threshold"]) if valid else None,
        "profile":profile["profile"],"threshold":metric["threshold"],
        "limitation":profile["threshold_meaning"],"selection":selection}
    # Stable field names for persisted consumers of the original temperature tool.
    for field in ("first_third_mean","last_third_mean"):
        summary[metric["prefix"]+"_"+field]=result.get(field)
    summary[metric["key"]+"_definition"]=result.get("definition","")
    return summary

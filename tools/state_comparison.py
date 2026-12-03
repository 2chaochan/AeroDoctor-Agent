"""Comparability first; even a positive result is scoped to the compared data."""
from .anomaly_analysis import summarize

def compare_states(catalog,before_ref,after_ref,profile):
    before=catalog.record(before_ref);after=catalog.record(after_ref)
    reason=None
    if before_ref==after_ref:reason="Same record cannot be its own post-maintenance trace"
    elif before["simulated"]!=after["simulated"]:reason="Cannot mix real and simulated records"
    elif not before.get("comparison_group") or before.get("comparison_group")!=after.get("comparison_group"):
        reason="No verified pairing or explicitly declared simulation group"
    elif before["units"]!=after["units"] or "unverified" in before["units"]:reason="Units are unverified or inconsistent"
    if reason:return {"outcome":"INCONCLUSIVE","reason":reason}
    b=summarize(catalog.load(before_ref,profile["channels"]),profile)
    a=summarize(catalog.load(after_ref,profile["channels"]),profile)
    if not b["valid"] or not a["valid"]:
        return {"outcome":"INCONCLUSIVE","reason":"Insufficient valid samples or excessive missing data"}
    for channel,tolerance in profile["operating_tolerances"].items():
        if abs(b["channels"][channel]["mean"]-a["channels"][channel]["mean"])>tolerance:
            return {"outcome":"INCONCLUSIVE","reason":"Operating conditions differ: "+channel}
    if not b["statistical_flag"]:
        return {"outcome":"INCONCLUSIVE","reason":"Original anomaly was not detected by the configured profile"}
    return {"outcome":"PERSISTENT" if a["statistical_flag"] else "NOT_REDETECTED",
            "before":b,"after":a,"is_simulated":before["simulated"],
            "scope":"Only this statistical pattern and compared traces; no causal repair or airworthiness conclusion."}

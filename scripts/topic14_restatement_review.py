"""Compare admitted SSI history vintages and plan corporate-action windows."""
from datetime import timedelta


def event_windows(start, end):
    """Inclusive ranges for the provider's five-day request limit."""
    while start<=end:
        last=min(start+timedelta(days=4),end)
        yield start,last
        start=last+timedelta(days=1)


def assess_restatement(previous, candidate, events, *, previous_basis, candidate_basis, unit_matches):
    """Compare normalized same-symbol OHLC tuples keyed by session after source verification."""
    if not unit_matches or previous_basis=="UNKNOWN" or previous_basis!=candidate_basis:
        return {"decision":"BASIS_REVIEW","changed":[]}
    changed=sorted(day for day in previous.keys() & candidate.keys() if previous[day]!=candidate[day])
    if changed:
        return {"decision":"REBUILD_ISOLATED","changed":changed}
    if previous.keys()-candidate.keys() or not previous:
        return {"decision":"INCOMPLETE_OVERLAP","changed":[]}
    if any(not e.get("exrightDate") or not e.get("ratio") for e in events):
        return {"decision":"EVENT_METADATA_REVIEW","changed":[]}
    return {"decision":"OBSERVED_PREFIX_MATCH","changed":[]}

"""Content-free latency summaries. Missing stages never count as zero."""
from math import ceil


def percentiles(values):
    ordered = sorted(values)
    result = {"n": len(ordered)}
    for p in (50, 95):
        result[f"p{p}"] = round(ordered[ceil(len(ordered) * p / 100) - 1], 2) if ordered else None
    return result


def latencies(rows):
    return {stage: percentiles(
        (row[stage] - row["accepted_at"]) * 1000 for row in rows
        if row["accepted_at"] is not None and row[stage] is not None
        and row[stage] >= row["accepted_at"]
    ) for stage in ("searchable_at", "scoring_started", "score_saved", "note_written")}

"""Quota changes, distinct from token usage and message counts."""
from bisect import bisect_right
from datetime import datetime, timedelta

from type_b import analytics, forecast


def distribution(history, now, daily):
    """Local calendar days or rolling hours. Never allocate a gap to an hour."""
    if daily:
        midnight = datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0)
        # Windows mktime cannot represent dates before the Unix epoch.
        base = now-(datetime.fromtimestamp(now)-midnight).total_seconds()
        starts = [(midnight - timedelta(days=i)).timestamp() if base > 7*86400
                  else base-i*86400 for i in range(6,-1,-1)]
    else:
        starts = [now - 3600*i for i in range(24, 0, -1)]
    edges = starts + [now]
    rows = [dict(start=a, end=b, value=None, seconds=0) for a,b in zip(starts, edges[1:])]
    points = forecast.stable_readings(analytics._history(history, starts[0], now))
    unplaced = breaks = 0
    for prev, point in zip(points, points[1:]):
        t, before, reset = prev
        u, after, deadline = point
        if u-t > forecast.MAX_GAP:
            breaks += 1
            if reset and u < reset and forecast.same_deadline(reset, deadline):
                unplaced += max(0, before-after)
            continue
        if not forecast.comparable(prev,point):
            continue
        # Count consumption when observed, but split observation time at bin boundaries.
        i = bisect_right(starts,u)-1
        rows[i]["value"] = (rows[i]["value"] or 0) + before-after
        for j in range(bisect_right(starts,t)-1,i+1):
            rows[j]["seconds"] += min(u,edges[j+1]) - max(t,edges[j])
    values = [row["value"] for row in rows if row["value"] is not None]
    return dict(rows=rows,total=sum(values) if values else None,
                unplaced=unplaced,breaks=breaks,seconds=sum(r["seconds"] for r in rows))

"""The console's read-only data layer: plain dicts, served as JSON through /api/* to the Next.js front end.
ops: diagnostics (/ops). portfolio, studio, exceptions: the shell.

The ops functions are re-exported here so `from services.dashboard import data; data.lag(...)` keeps working.
"""

from services.dashboard.data.ops import *  # noqa: F401,F403
from services.dashboard.data.ops import (  # noqa: F401  (names used across the package and in tests)
    COLD_GAP_S, QUERIES, RANGES, dlq, dlq_entry, iso, lag, narrative, nearest_rank, render_query, status, workspace_processors,
    workspace_stats,
)

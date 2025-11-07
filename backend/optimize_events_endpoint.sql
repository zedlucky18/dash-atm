-- Database optimization script for /api/v1/atm/status/trends/overall/events endpoint
-- This script creates indexes to improve query performance from >500ms to <200ms

-- Index for time-based queries on terminal_details
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_terminal_details_retrieved_date_status ON terminal_details (
    retrieved_date DESC,
    fetched_status
)
WHERE
    fetched_status IS NOT NULL;

-- Composite index for terminal and time-based queries
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_terminal_details_terminal_time_status ON terminal_details (
    terminal_id,
    retrieved_date DESC,
    fetched_status
)
WHERE
    fetched_status IS NOT NULL;

-- Index for time bucketing operations (hour truncation) - without time-based predicate
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_terminal_details_hour_bucket ON terminal_details (
    DATE_TRUNC ('hour', retrieved_date),
    terminal_id,
    fetched_status
)
WHERE
    fetched_status IS NOT NULL;

-- Partial index for recent data optimization - without time-based predicate
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_terminal_details_recent_data ON terminal_details (
    retrieved_date DESC,
    terminal_id,
    fetched_status
)
WHERE
    fetched_status IS NOT NULL;

-- Statistics update to help query planner
ANALYZE terminal_details;

-- Verify indexes were created
SELECT
    schemaname,
    tablename,
    indexname,
    indexdef
FROM pg_indexes
WHERE
    tablename = 'terminal_details'
    AND indexname LIKE 'idx_terminal_details_%'
ORDER BY indexname;
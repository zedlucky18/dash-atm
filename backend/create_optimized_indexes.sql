-- Optimized Database Indexes for Events Endpoint (Fixed Version)
-- This version avoids the IMMUTABLE function issue by removing NOW() from predicates

-- Drop any problematic indexes first (if they exist)
DROP INDEX CONCURRENTLY IF EXISTS idx_terminal_details_recent_week;

-- Core indexes for the optimized query
-- 1. Primary time-based index for date range queries
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_terminal_details_time_status 
ON terminal_details (retrieved_date DESC, fetched_status) 
WHERE fetched_status IS NOT NULL;

-- 2. Composite index for terminal + time queries  
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_terminal_details_terminal_time 
ON terminal_details (terminal_id, retrieved_date DESC, fetched_status) 
WHERE fetched_status IS NOT NULL;

-- 3. Time bucketing index for hour truncation operations
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_terminal_details_hour_bucket 
ON terminal_details (DATE_TRUNC('hour', retrieved_date), terminal_id, fetched_status) 
WHERE fetched_status IS NOT NULL;

-- 4. Optimized index for the most common query pattern
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_terminal_details_optimized 
ON terminal_details (retrieved_date DESC, terminal_id, fetched_status) 
WHERE fetched_status IS NOT NULL;

-- 5. Additional index for minute-level bucketing (used in 15-minute intervals)
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_terminal_details_minute_bucket 
ON terminal_details (
    DATE_TRUNC('hour', retrieved_date), 
    EXTRACT(MINUTE FROM retrieved_date), 
    terminal_id, 
    fetched_status
) 
WHERE fetched_status IS NOT NULL;

-- Update table statistics to help the query planner
ANALYZE terminal_details;

-- Show created indexes
SELECT 
    schemaname,
    tablename, 
    indexname,
    pg_size_pretty(pg_relation_size(indexname::regclass)) as size
FROM pg_indexes 
WHERE tablename = 'terminal_details' 
    AND indexname LIKE 'idx_terminal_details_%'
ORDER BY indexname;

-- Show table statistics
SELECT 
    schemaname,
    tablename,
    n_tup_ins as inserts,
    n_tup_upd as updates,
    n_tup_del as deletes,
    n_live_tup as live_rows,
    n_dead_tup as dead_rows,
    last_analyze,
    last_autoanalyze
FROM pg_stat_user_tables 
WHERE tablename = 'terminal_details';
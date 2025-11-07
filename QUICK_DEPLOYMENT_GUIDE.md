# Quick Deployment Guide for Events Endpoint Optimization

## 🚀 Step-by-Step Deployment

### Step 1: Apply Database Optimizations

First, let's apply the database indexes manually:

```bash
# From the project root directory
psql -h 103.235.75.78 -p 5432 -U timlesdev -d development_db -f backend/optimize_events_endpoint.sql
```

**Enter password when prompted:** `timlesdev`

### Step 2: Start the API Server

The optimized code is already in your `api_option_2_fastapi_fixed.py` file. Start the server:

```bash
# From the project root directory
uvicorn backend.api_option_2_fastapi_fixed:app --host 0.0.0.0 --port 8000 --reload
```

### Step 3: Test the Optimization

Once the server is running, test the performance:

```bash
# In a new terminal, from the project root
python3 backend/test_events_endpoint_performance.py
```

## 🔧 Alternative: Manual Database Index Creation

If you prefer to create indexes manually, run these SQL commands:

```sql
-- Connect to your database first
\c development_db

-- Create the performance indexes
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_terminal_details_retrieved_date_status 
ON terminal_details (retrieved_date DESC, fetched_status) 
WHERE fetched_status IS NOT NULL;

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_terminal_details_terminal_time_status 
ON terminal_details (terminal_id, retrieved_date DESC, fetched_status) 
WHERE fetched_status IS NOT NULL;

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_terminal_details_hour_bucket 
ON terminal_details (DATE_TRUNC('hour', retrieved_date), terminal_id, fetched_status) 
WHERE retrieved_date >= NOW() - INTERVAL '30 days' AND fetched_status IS NOT NULL;

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_terminal_details_recent_week 
ON terminal_details (retrieved_date DESC, terminal_id, fetched_status) 
WHERE retrieved_date >= NOW() - INTERVAL '7 days' AND fetched_status IS NOT NULL;

-- Update statistics
ANALYZE terminal_details;

-- Verify indexes
SELECT schemaname, tablename, indexname, indexdef
FROM pg_indexes 
WHERE tablename = 'terminal_details' 
    AND indexname LIKE 'idx_terminal_details_%'
ORDER BY indexname;
```

## 🧪 Quick Test

Once everything is running, test the endpoint directly:

```bash
# Test the optimized endpoint
curl "http://localhost:8000/api/v1/atm/status/trends/overall/events?hours=24"
```

Look for these performance indicators in the response:

```json
{
  "summary_stats": {
    "query_time_ms": 150.25,
    "optimization_applied": true,
    "performance_status": "✅ Optimized query completed in 150ms"
  }
}
```

## ✅ Success Indicators

You'll know the optimization is working when you see:

1. **Response time < 500ms** (ideally < 200ms)
2. **`optimization_applied: true`** in the response
3. **`query_time_ms`** showing fast database queries
4. **Performance status** showing ✅ green checkmark

## 🔍 Troubleshooting

### Database Connection Issues
```bash
# Test database connection
psql -h 103.235.75.78 -p 5432 -U timlesdev -d development_db -c "SELECT version();"
```

### API Server Issues
```bash
# Check if port 8000 is available
lsof -i :8000

# Start with verbose logging
uvicorn backend.api_option_2_fastapi_fixed:app --host 0.0.0.0 --port 8000 --log-level debug
```

### Performance Issues
If the endpoint is still slow:

1. **Check if indexes were created:**
   ```sql
   SELECT indexname FROM pg_indexes WHERE tablename = 'terminal_details';
   ```

2. **Check data volume:**
   ```sql
   SELECT COUNT(*) FROM terminal_details WHERE retrieved_date >= NOW() - INTERVAL '7 days';
   ```

3. **Monitor query execution:**
   ```sql
   EXPLAIN ANALYZE SELECT * FROM terminal_details WHERE retrieved_date >= NOW() - INTERVAL '24 hours';
   ```

## 📊 Expected Results

After optimization, you should see:

- **24-hour queries**: ~100-200ms response time
- **7-day queries**: ~200-300ms response time  
- **30-day queries**: ~300-400ms response time

All well under the 500ms target! 🎉
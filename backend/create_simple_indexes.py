#!/usr/bin/env python3
"""
Create simple, effective database indexes for the optimized events endpoint
"""

import asyncio
import asyncpg
import os
import sys

# Database configuration
DB_CONFIG = {
    'host': os.getenv('DB_HOST', '103.235.75.78'),
    'port': int(os.getenv('DB_PORT', 5432)),
    'database': os.getenv('DB_NAME', 'development_db'),
    'user': os.getenv('DB_USER', 'timlesdev'),
    'password': os.getenv('DB_PASSWORD', 'timlesdev')
}

# Simple, effective indexes for the optimized query
PERFORMANCE_INDEXES = [
    {
        'name': 'idx_terminal_details_date_status_optimized',
        'sql': '''
            CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_terminal_details_date_status_optimized 
            ON terminal_details (retrieved_date DESC, fetched_status) 
            WHERE fetched_status IS NOT NULL
        ''',
        'purpose': 'Primary index for date range + status filtering'
    },
    {
        'name': 'idx_terminal_details_terminal_date_optimized',
        'sql': '''
            CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_terminal_details_terminal_date_optimized 
            ON terminal_details (terminal_id, retrieved_date DESC) 
            WHERE fetched_status IS NOT NULL
        ''',
        'purpose': 'Terminal-specific queries with date ordering'
    },
    {
        'name': 'idx_terminal_details_status_terminal_date',
        'sql': '''
            CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_terminal_details_status_terminal_date 
            ON terminal_details (fetched_status, terminal_id, retrieved_date DESC)
        ''',
        'purpose': 'Status-based filtering with terminal grouping'
    }
]

async def create_performance_indexes():
    """Create simple, effective indexes for the optimized events endpoint"""
    
    print("🚀 Creating Performance Indexes for Optimized Events Endpoint")
    print("=" * 70)
    print(f"Database: {DB_CONFIG['host']}:{DB_CONFIG['port']}/{DB_CONFIG['database']}")
    print("Strategy: Simple column indexes (no function expressions)")
    print()
    
    try:
        # Connect to database
        print("📡 Connecting to database...")
        conn = await asyncpg.connect(**DB_CONFIG)
        print("✅ Connected successfully")
        
        # Check table exists and get basic stats
        table_exists = await conn.fetchval("""
            SELECT EXISTS (
                SELECT FROM information_schema.tables 
                WHERE table_schema = 'public' AND table_name = 'terminal_details'
            )
        """)
        
        if not table_exists:
            print("❌ ERROR: terminal_details table not found")
            return False
        
        # Get table statistics
        stats = await conn.fetchrow("""
            SELECT 
                COUNT(*) as total_rows,
                COUNT(CASE WHEN retrieved_date >= NOW() - INTERVAL '7 days' THEN 1 END) as recent_rows,
                COUNT(CASE WHEN fetched_status IS NOT NULL THEN 1 END) as rows_with_status,
                COUNT(DISTINCT terminal_id) as unique_terminals
            FROM terminal_details
        """)
        
        print(f"📊 Table Statistics:")
        print(f"   Total rows: {stats['total_rows']:,}")
        print(f"   Recent rows (7 days): {stats['recent_rows']:,}")
        print(f"   Rows with status: {stats['rows_with_status']:,}")
        print(f"   Unique terminals: {stats['unique_terminals']:,}")
        
        # Create indexes
        print(f"\n🔨 Creating performance indexes...")
        created_count = 0
        
        for index in PERFORMANCE_INDEXES:
            index_name = index['name']
            index_sql = index['sql']
            purpose = index['purpose']
            
            try:
                # Check if index already exists
                exists = await conn.fetchval("""
                    SELECT EXISTS (
                        SELECT 1 FROM pg_indexes 
                        WHERE indexname = $1 AND tablename = 'terminal_details'
                    )
                """, index_name)
                
                if exists:
                    print(f"   ⏭️  {index_name} already exists")
                else:
                    print(f"   🔨 Creating {index_name}...")
                    print(f"      Purpose: {purpose}")
                    await conn.execute(index_sql)
                    print(f"   ✅ {index_name} created successfully")
                    created_count += 1
                    
            except Exception as e:
                print(f"   ❌ Failed to create {index_name}: {e}")
        
        # Update table statistics
        print(f"\n📊 Updating table statistics...")
        await conn.execute("ANALYZE terminal_details")
        print(f"✅ Statistics updated")
        
        # Show all indexes
        print(f"\n📋 Current indexes on terminal_details:")
        indexes = await conn.fetch("""
            SELECT 
                indexname,
                pg_size_pretty(pg_relation_size(indexname::regclass)) as size
            FROM pg_indexes 
            WHERE tablename = 'terminal_details'
            ORDER BY indexname
        """)
        
        for idx in indexes:
            marker = "🆕" if any(perf_idx['name'] == idx['indexname'] for perf_idx in PERFORMANCE_INDEXES) else "📌"
            print(f"   {marker} {idx['indexname']} ({idx['size']})")
        
        # Test query performance
        print(f"\n🧪 Testing optimized query performance...")
        
        # Test the actual query pattern used by the optimized endpoint
        test_query = """
            WITH sampled_events AS (
                SELECT 
                    retrieved_date,
                    terminal_id,
                    fetched_status,
                    EXTRACT(EPOCH FROM retrieved_date)::bigint / (30 * 60) as time_bucket
                FROM terminal_details
                WHERE retrieved_date >= NOW() - INTERVAL '24 hours'
                    AND retrieved_date <= NOW()
                    AND fetched_status IS NOT NULL
                LIMIT 1000
            )
            SELECT COUNT(*) as sample_count
            FROM sampled_events
        """
        
        start_time = await conn.fetchval("SELECT EXTRACT(EPOCH FROM NOW())")
        result = await conn.fetchval(test_query)
        end_time = await conn.fetchval("SELECT EXTRACT(EPOCH FROM NOW())")
        
        query_time_ms = (end_time - start_time) * 1000
        
        print(f"   Sample query processed {result} rows in {query_time_ms:.2f}ms")
        
        if query_time_ms < 100:
            print(f"   🎉 EXCELLENT: Query performance is optimal!")
        elif query_time_ms < 500:
            print(f"   ✅ GOOD: Query performance meets targets")
        else:
            print(f"   ⚠️  SLOW: Query may need further optimization")
        
        await conn.close()
        
        print(f"\n🎉 Performance indexes setup complete!")
        print(f"   Created: {created_count} new indexes")
        print(f"   Total indexes: {len(indexes)}")
        
        print(f"\n💡 Next Steps:")
        print(f"   1. Start API server: uvicorn backend.api_option_2_fastapi_fixed:app --host 0.0.0.0 --port 8000")
        print(f"   2. Test performance: python3 backend/test_optimized_events.py")
        
        print(f"\n📈 Expected Performance:")
        print(f"   • 24-hour queries: ~100-200ms")
        print(f"   • 7-day queries: ~200-300ms")
        print(f"   • 30-day queries: ~300-400ms")
        print(f"   • Data points limited: 48/84/120 max")
        
        return True
        
    except Exception as e:
        print(f"❌ ERROR: {e}")
        return False

async def main():
    success = await create_performance_indexes()
    if not success:
        sys.exit(1)

if __name__ == "__main__":
    asyncio.run(main())
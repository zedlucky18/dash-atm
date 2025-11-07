#!/usr/bin/env python3
"""
Simple database indexes for events endpoint optimization
This version uses only basic column indexes without any functions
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

# Simple indexes without any functions
SIMPLE_INDEXES = [
    {
        'name': 'idx_terminal_details_retrieved_date_desc',
        'sql': '''
            CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_terminal_details_retrieved_date_desc 
            ON terminal_details (retrieved_date DESC)
        '''
    },
    {
        'name': 'idx_terminal_details_status_date',
        'sql': '''
            CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_terminal_details_status_date 
            ON terminal_details (fetched_status, retrieved_date DESC) 
            WHERE fetched_status IS NOT NULL
        '''
    },
    {
        'name': 'idx_terminal_details_terminal_date_status',
        'sql': '''
            CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_terminal_details_terminal_date_status 
            ON terminal_details (terminal_id, retrieved_date DESC, fetched_status) 
            WHERE fetched_status IS NOT NULL
        '''
    },
    {
        'name': 'idx_terminal_details_date_status_terminal',
        'sql': '''
            CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_terminal_details_date_status_terminal 
            ON terminal_details (retrieved_date DESC, fetched_status, terminal_id) 
            WHERE fetched_status IS NOT NULL
        '''
    }
]

async def create_simple_indexes():
    """Create simple database indexes without function expressions"""
    
    print("🔧 Creating simple database indexes for events endpoint optimization")
    print("=" * 70)
    print(f"Database: {DB_CONFIG['host']}:{DB_CONFIG['port']}/{DB_CONFIG['database']}")
    print("Note: Using simple column indexes only (no function expressions)")
    print()
    
    try:
        # Connect to database
        print("📡 Connecting to database...")
        conn = await asyncpg.connect(
            host=DB_CONFIG['host'],
            port=DB_CONFIG['port'],
            database=DB_CONFIG['database'],
            user=DB_CONFIG['user'],
            password=DB_CONFIG['password']
        )
        print("✅ Connected successfully")
        
        # Check table exists
        table_exists = await conn.fetchval("""
            SELECT EXISTS (
                SELECT FROM information_schema.tables 
                WHERE table_schema = 'public' 
                AND table_name = 'terminal_details'
            )
        """)
        
        if not table_exists:
            print("❌ ERROR: terminal_details table not found")
            return False
        
        print("✅ terminal_details table found")
        
        # Get table row count for context
        row_count = await conn.fetchval("SELECT COUNT(*) FROM terminal_details")
        recent_count = await conn.fetchval("""
            SELECT COUNT(*) FROM terminal_details 
            WHERE retrieved_date >= NOW() - INTERVAL '7 days'
        """)
        
        print(f"📊 Table statistics:")
        print(f"   Total rows: {row_count:,}")
        print(f"   Recent rows (7 days): {recent_count:,}")
        
        # Create simple indexes
        print(f"\n🔨 Creating simple indexes...")
        created_count = 0
        
        for index in SIMPLE_INDEXES:
            index_name = index['name']
            index_sql = index['sql']
            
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
                    await conn.execute(index_sql)
                    print(f"   ✅ {index_name} created successfully")
                    created_count += 1
                    
            except Exception as e:
                print(f"   ❌ Failed to create {index_name}: {e}")
        
        # Update table statistics
        print(f"\n📊 Updating table statistics...")
        await conn.execute("ANALYZE terminal_details")
        print(f"✅ Statistics updated")
        
        # Show all indexes on the table
        print(f"\n📋 All indexes on terminal_details:")
        indexes = await conn.fetch("""
            SELECT 
                indexname,
                pg_size_pretty(pg_relation_size(indexname::regclass)) as size,
                indexdef
            FROM pg_indexes 
            WHERE tablename = 'terminal_details'
            ORDER BY indexname
        """)
        
        for idx in indexes:
            print(f"   📌 {idx['indexname']} ({idx['size']})")
        
        # Test query performance with different patterns
        print(f"\n🧪 Testing query performance...")
        
        # Test 1: Simple date range query
        start_time = await conn.fetchval("SELECT EXTRACT(EPOCH FROM NOW())")
        result1 = await conn.fetchval("""
            SELECT COUNT(*) 
            FROM terminal_details 
            WHERE retrieved_date >= NOW() - INTERVAL '24 hours'
        """)
        end_time = await conn.fetchval("SELECT EXTRACT(EPOCH FROM NOW())")
        query1_time = (end_time - start_time) * 1000
        
        # Test 2: Date + status query
        start_time = await conn.fetchval("SELECT EXTRACT(EPOCH FROM NOW())")
        result2 = await conn.fetchval("""
            SELECT COUNT(*) 
            FROM terminal_details 
            WHERE retrieved_date >= NOW() - INTERVAL '24 hours' 
                AND fetched_status IS NOT NULL
        """)
        end_time = await conn.fetchval("SELECT EXTRACT(EPOCH FROM NOW())")
        query2_time = (end_time - start_time) * 1000
        
        # Test 3: Aggregation query (similar to events endpoint)
        start_time = await conn.fetchval("SELECT EXTRACT(EPOCH FROM NOW())")
        result3 = await conn.fetchrow("""
            SELECT 
                COUNT(*) as total_records,
                COUNT(DISTINCT terminal_id) as unique_terminals,
                COUNT(CASE WHEN fetched_status = 'AVAILABLE' THEN 1 END) as available_count
            FROM terminal_details 
            WHERE retrieved_date >= NOW() - INTERVAL '24 hours' 
                AND fetched_status IS NOT NULL
        """)
        end_time = await conn.fetchval("SELECT EXTRACT(EPOCH FROM NOW())")
        query3_time = (end_time - start_time) * 1000
        
        print(f"   Test 1 - Date range: {result1} rows in {query1_time:.2f}ms")
        print(f"   Test 2 - Date + status: {result2} rows in {query2_time:.2f}ms")
        print(f"   Test 3 - Aggregation: {result3['total_records']} rows, {result3['unique_terminals']} terminals in {query3_time:.2f}ms")
        
        # Performance assessment
        max_time = max(query1_time, query2_time, query3_time)
        if max_time < 100:
            print(f"   🎉 EXCELLENT: All queries under 100ms!")
        elif max_time < 500:
            print(f"   ✅ GOOD: All queries under 500ms")
        else:
            print(f"   ⚠️  SLOW: Some queries over 500ms - may need more optimization")
        
        await conn.close()
        
        print(f"\n🎉 Simple database indexes created successfully!")
        print(f"   Created: {created_count} new indexes")
        print(f"   Total indexes: {len(indexes)}")
        print(f"\n💡 Next steps:")
        print(f"   1. Start API server: uvicorn backend.api_option_2_fastapi_fixed:app --host 0.0.0.0 --port 8000")
        print(f"   2. Test events endpoint: python3 backend/quick_test_events.py")
        print(f"\n📝 Note: These simple indexes should provide good performance")
        print(f"   for the optimized query without function expression issues.")
        
        return True
        
    except Exception as e:
        print(f"❌ ERROR: {e}")
        return False

async def main():
    """Main function"""
    success = await create_simple_indexes()
    if not success:
        sys.exit(1)

if __name__ == "__main__":
    asyncio.run(main())
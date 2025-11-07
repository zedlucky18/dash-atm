#!/usr/bin/env python3
"""
Fix database indexes for events endpoint optimization
This version avoids the IMMUTABLE function issue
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

# Fixed indexes without NOW() function
FIXED_INDEXES = [
    {
        'name': 'idx_terminal_details_time_status',
        'sql': '''
            CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_terminal_details_time_status 
            ON terminal_details (retrieved_date DESC, fetched_status) 
            WHERE fetched_status IS NOT NULL
        '''
    },
    {
        'name': 'idx_terminal_details_terminal_time',
        'sql': '''
            CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_terminal_details_terminal_time 
            ON terminal_details (terminal_id, retrieved_date DESC, fetched_status) 
            WHERE fetched_status IS NOT NULL
        '''
    },
    {
        'name': 'idx_terminal_details_date_terminal_status',
        'sql': '''
            CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_terminal_details_date_terminal_status 
            ON terminal_details (retrieved_date, terminal_id, fetched_status) 
            WHERE fetched_status IS NOT NULL
        '''
    },
    {
        'name': 'idx_terminal_details_optimized',
        'sql': '''
            CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_terminal_details_optimized 
            ON terminal_details (retrieved_date DESC, terminal_id, fetched_status) 
            WHERE fetched_status IS NOT NULL
        '''
    }
]

async def fix_indexes():
    """Fix database indexes by removing problematic ones and creating working ones"""
    
    print("🔧 Fixing database indexes for events endpoint optimization")
    print("=" * 70)
    print(f"Database: {DB_CONFIG['host']}:{DB_CONFIG['port']}/{DB_CONFIG['database']}")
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
        
        # Drop problematic indexes first
        print("\n🗑️  Removing problematic indexes...")
        problematic_indexes = [
            'idx_terminal_details_hour_bucket',
            'idx_terminal_details_recent_week'
        ]
        
        for index_name in problematic_indexes:
            try:
                # Check if index exists first
                exists = await conn.fetchval("""
                    SELECT EXISTS (
                        SELECT 1 FROM pg_indexes 
                        WHERE indexname = $1 AND tablename = 'terminal_details'
                    )
                """, index_name)
                
                if exists:
                    print(f"   🗑️  Dropping {index_name}...")
                    await conn.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {index_name}")
                    print(f"   ✅ {index_name} dropped")
                else:
                    print(f"   ⏭️  {index_name} doesn't exist")
            except Exception as e:
                print(f"   ⚠️  Could not drop {index_name}: {e}")
        
        # Create fixed indexes
        print("\n🔨 Creating fixed indexes...")
        created_count = 0
        
        for index in FIXED_INDEXES:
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
        
        # Show final index status
        print(f"\n📋 Final index status:")
        indexes = await conn.fetch("""
            SELECT 
                indexname,
                pg_size_pretty(pg_relation_size(indexname::regclass)) as size
            FROM pg_indexes 
            WHERE tablename = 'terminal_details' 
                AND indexname LIKE 'idx_terminal_details_%'
            ORDER BY indexname
        """)
        
        for idx in indexes:
            print(f"   ✅ {idx['indexname']} ({idx['size']})")
        
        # Test a sample query to verify performance
        print(f"\n🧪 Testing query performance...")
        start_time = await conn.fetchval("SELECT EXTRACT(EPOCH FROM NOW())")
        
        test_result = await conn.fetchval("""
            SELECT COUNT(*) 
            FROM terminal_details 
            WHERE retrieved_date >= NOW() - INTERVAL '24 hours' 
                AND fetched_status IS NOT NULL
        """)
        
        end_time = await conn.fetchval("SELECT EXTRACT(EPOCH FROM NOW())")
        query_time_ms = (end_time - start_time) * 1000
        
        print(f"   Query returned {test_result} rows in {query_time_ms:.2f}ms")
        
        if query_time_ms < 100:
            print(f"   🎉 EXCELLENT: Query performance is optimal!")
        elif query_time_ms < 500:
            print(f"   ✅ GOOD: Query performance is acceptable")
        else:
            print(f"   ⚠️  SLOW: Query may need further optimization")
        
        await conn.close()
        
        print(f"\n🎉 Database index fix complete!")
        print(f"   Created: {created_count} new indexes")
        print(f"   Total: {len(indexes)} optimization indexes")
        print(f"\n💡 Next steps:")
        print(f"   1. Start API server: uvicorn backend.api_option_2_fastapi_fixed:app --host 0.0.0.0 --port 8000")
        print(f"   2. Test performance: python3 backend/quick_test_events.py")
        
        return True
        
    except Exception as e:
        print(f"❌ ERROR: {e}")
        return False

async def main():
    """Main function"""
    success = await fix_indexes()
    if not success:
        sys.exit(1)

if __name__ == "__main__":
    asyncio.run(main())
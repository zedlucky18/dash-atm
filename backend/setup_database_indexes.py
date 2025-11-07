#!/usr/bin/env python3
"""
Setup database indexes for events endpoint optimization
"""

import asyncio
import asyncpg
import os
import sys
from datetime import datetime

# Database configuration
DB_CONFIG = {
    'host': os.getenv('DB_HOST', '103.235.75.78'),
    'port': int(os.getenv('DB_PORT', 5432)),
    'database': os.getenv('DB_NAME', 'development_db'),
    'user': os.getenv('DB_USER', 'timlesdev'),
    'password': os.getenv('DB_PASSWORD', 'timlesdev')
}

# Index creation SQL
INDEXES = [
    {
        'name': 'idx_terminal_details_retrieved_date_status',
        'sql': '''
            CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_terminal_details_retrieved_date_status 
            ON terminal_details (retrieved_date DESC, fetched_status) 
            WHERE fetched_status IS NOT NULL
        '''
    },
    {
        'name': 'idx_terminal_details_terminal_time_status',
        'sql': '''
            CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_terminal_details_terminal_time_status 
            ON terminal_details (terminal_id, retrieved_date DESC, fetched_status) 
            WHERE fetched_status IS NOT NULL
        '''
    },
    {
        'name': 'idx_terminal_details_hour_bucket',
        'sql': '''
            CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_terminal_details_hour_bucket 
            ON terminal_details (DATE_TRUNC('hour', retrieved_date), terminal_id, fetched_status) 
            WHERE fetched_status IS NOT NULL
        '''
    },
    {
        'name': 'idx_terminal_details_recent_data',
        'sql': '''
            CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_terminal_details_recent_data 
            ON terminal_details (retrieved_date DESC, terminal_id, fetched_status) 
            WHERE fetched_status IS NOT NULL
        '''
    }
]

async def create_indexes():
    """Create database indexes for performance optimization"""
    
    print("🚀 Setting up database indexes for events endpoint optimization")
    print("=" * 70)
    print(f"Database: {DB_CONFIG['host']}:{DB_CONFIG['port']}/{DB_CONFIG['database']}")
    print(f"User: {DB_CONFIG['user']}")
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
        
        # Check if terminal_details table exists
        table_exists = await conn.fetchval("""
            SELECT EXISTS (
                SELECT FROM information_schema.tables 
                WHERE table_schema = 'public' 
                AND table_name = 'terminal_details'
            )
        """)
        
        if not table_exists:
            print("❌ ERROR: terminal_details table not found")
            print("   Please ensure the table exists before creating indexes")
            return False
        
        print("✅ terminal_details table found")
        
        # Check existing indexes
        print("\n📋 Checking existing indexes...")
        existing_indexes = await conn.fetch("""
            SELECT indexname 
            FROM pg_indexes 
            WHERE tablename = 'terminal_details' 
                AND indexname LIKE 'idx_terminal_details_%'
        """)
        
        existing_index_names = [row['indexname'] for row in existing_indexes]
        print(f"   Found {len(existing_index_names)} existing optimization indexes")
        
        # Create indexes
        print("\n🔧 Creating performance indexes...")
        created_count = 0
        
        for index in INDEXES:
            index_name = index['name']
            index_sql = index['sql']
            
            if index_name in existing_index_names:
                print(f"   ⏭️  {index_name} already exists")
            else:
                try:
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
        
        # Verify all indexes
        print(f"\n🔍 Verifying indexes...")
        final_indexes = await conn.fetch("""
            SELECT indexname, indexdef
            FROM pg_indexes 
            WHERE tablename = 'terminal_details' 
                AND indexname LIKE 'idx_terminal_details_%'
            ORDER BY indexname
        """)
        
        print(f"   Total optimization indexes: {len(final_indexes)}")
        for idx in final_indexes:
            print(f"   ✅ {idx['indexname']}")
        
        await conn.close()
        
        print(f"\n🎉 Database optimization complete!")
        print(f"   Created: {created_count} new indexes")
        print(f"   Total: {len(final_indexes)} optimization indexes")
        print(f"\n💡 Next steps:")
        print(f"   1. Start the API server: uvicorn backend.api_option_2_fastapi_fixed:app --host 0.0.0.0 --port 8000")
        print(f"   2. Test performance: python3 backend/quick_test_events.py")
        
        return True
        
    except asyncpg.exceptions.InvalidPasswordError:
        print("❌ ERROR: Invalid database password")
        print("   Please check your database credentials")
        return False
    except asyncpg.exceptions.ConnectionDoesNotExistError:
        print("❌ ERROR: Cannot connect to database")
        print("   Please check database host, port, and network connectivity")
        return False
    except Exception as e:
        print(f"❌ ERROR: {e}")
        return False

async def main():
    """Main function"""
    success = await create_indexes()
    if not success:
        sys.exit(1)

if __name__ == "__main__":
    asyncio.run(main())
#!/usr/bin/env python3
"""
Database Connection Test Script
Tests various SSL modes and connection parameters
"""

import psycopg2
import os
from dotenv import load_dotenv
import sys

# Load environment variables
load_dotenv()

def test_connection(sslmode='require', show_details=True):
    """Test database connection with specific SSL mode"""
    
    config = {
        "host": os.getenv('DB_HOST'),
        "port": int(os.getenv('DB_PORT', '5432')),
        "database": os.getenv('DB_NAME'),
        "user": os.getenv('DB_USER'),
        "password": os.getenv('DB_PASSWORD'),
        "sslmode": sslmode,
        "connect_timeout": 10
    }
    
    if show_details:
        print(f"🔍 Testing connection with sslmode='{sslmode}':")
        print(f"   Host: {config['host']}")
        print(f"   Port: {config['port']}")
        print(f"   Database: {config['database']}")
        print(f"   User: {config['user']}")
    
    try:
        conn = psycopg2.connect(**config)
        cursor = conn.cursor()
        
        # Test basic query
        cursor.execute("SELECT version();")
        version = cursor.fetchone()[0]
        
        # Test user permissions
        cursor.execute("SELECT current_user, current_database();")
        user_info = cursor.fetchone()
        
        cursor.close()
        conn.close()
        
        print(f"✅ Connection successful!")
        if show_details:
            print(f"   PostgreSQL Version: {version.split(',')[0]}")
            print(f"   Connected as: {user_info[0]} to database '{user_info[1]}'")
        return True
        
    except psycopg2.OperationalError as e:
        error_msg = str(e).strip()
        print(f"❌ Connection failed: {error_msg}")
        
        # Provide specific guidance based on error type
        if "pg_hba.conf" in error_msg:
            print("💡 Solution: The database server needs to allow connections from your IP address.")
            print("   Contact your database administrator to add this entry to pg_hba.conf:")
            print(f"   host    all    all    150.228.169.143/32    md5")
            
        elif "SSL" in error_msg:
            print("💡 Solution: Try different SSL modes (disable, allow, prefer, require)")
            
        elif "timeout" in error_msg:
            print("💡 Solution: Check if the database server is running and accessible")
            
        return False
        
    except Exception as e:
        print(f"❌ Unexpected error: {e}")
        return False

def main():
    print("🗄️  PostgreSQL Connection Test")
    print("=" * 50)
    print()
    
    # Test different SSL modes
    ssl_modes = ['disable', 'allow', 'prefer', 'require']
    
    for i, mode in enumerate(ssl_modes):
        print(f"Test {i+1}/4:")
        success = test_connection(mode, show_details=(i==0))
        print()
        
        if success:
            print(f"🎯 Recommended SSL mode: {mode}")
            print(f"Update your .env file: DB_SSLMODE={mode}")
            break
    else:
        print("❌ All connection attempts failed.")
        print("\n🔧 Troubleshooting steps:")
        print("1. Verify VPS database server is running")
        print("2. Check firewall settings (port 5432)")
        print("3. Verify pg_hba.conf allows your IP address")
        print("4. Confirm database credentials are correct")
        sys.exit(1)

if __name__ == "__main__":
    main()
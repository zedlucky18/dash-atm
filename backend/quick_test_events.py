#!/usr/bin/env python3
"""
Quick test for the optimized events endpoint
"""

import requests
import time
import json

def test_events_endpoint():
    """Quick test of the events endpoint"""
    
    base_url = "http://localhost:8000"
    endpoint = "/api/v1/atm/status/trends/overall/events"
    
    print("🧪 Quick Test: Events Endpoint Optimization")
    print("=" * 50)
    
    # Test scenarios
    test_cases = [
        {"hours": 24, "description": "24 hours"},
        {"hours": 168, "description": "7 days"},
    ]
    
    for test_case in test_cases:
        hours = test_case["hours"]
        description = test_case["description"]
        
        print(f"\n📊 Testing {description} ({hours} hours)")
        print("-" * 30)
        
        url = f"{base_url}{endpoint}?hours={hours}"
        
        try:
            start_time = time.time()
            response = requests.get(url, timeout=10)
            end_time = time.time()
            
            response_time_ms = (end_time - start_time) * 1000
            
            if response.status_code == 200:
                data = response.json()
                
                # Extract performance metrics
                summary_stats = data.get('summary_stats', {})
                query_time_ms = summary_stats.get('query_time_ms', 0)
                data_points = summary_stats.get('data_points', 0)
                optimization_applied = summary_stats.get('optimization_applied', False)
                performance_status = summary_stats.get('performance_status', 'Unknown')
                sample_interval = summary_stats.get('sample_interval_minutes', 'N/A')
                
                print(f"✅ SUCCESS")
                print(f"   Response Time: {response_time_ms:.2f}ms")
                print(f"   Query Time: {query_time_ms:.2f}ms")
                print(f"   Data Points: {data_points}")
                print(f"   Sample Interval: {sample_interval} minutes")
                print(f"   Optimization Applied: {'✅' if optimization_applied else '❌'}")
                print(f"   Status: {performance_status}")
                
                # Performance assessment
                if response_time_ms < 200:
                    print(f"   🎉 EXCELLENT: Well under 500ms target!")
                elif response_time_ms < 500:
                    print(f"   ✅ GOOD: Meets 500ms target")
                else:
                    print(f"   ⚠️  SLOW: Exceeds 500ms target")
                    
            else:
                print(f"❌ ERROR: HTTP {response.status_code}")
                print(f"   Response Time: {response_time_ms:.2f}ms")
                print(f"   Error: {response.text[:200]}...")
                
        except requests.exceptions.Timeout:
            print(f"❌ TIMEOUT: Request took longer than 10 seconds")
        except requests.exceptions.ConnectionError:
            print(f"❌ CONNECTION ERROR: Cannot connect to {base_url}")
            print(f"   Make sure the API server is running:")
            print(f"   uvicorn backend.api_option_2_fastapi_fixed:app --host 0.0.0.0 --port 8000")
            break
        except Exception as e:
            print(f"❌ ERROR: {e}")
    
    print(f"\n🎯 Test Complete!")
    print(f"Expected: Response time < 500ms with optimization_applied: true")

if __name__ == "__main__":
    test_events_endpoint()
#!/usr/bin/env python3
"""
Test the optimized events endpoint performance
"""

import requests
import time
import json
import sys

def test_events_performance():
    """Test the optimized events endpoint"""
    
    base_url = "http://localhost:8000"
    endpoint = "/api/v1/atm/status/trends/overall/events"
    
    print("🚀 Testing Optimized Events Endpoint Performance")
    print("=" * 60)
    print(f"Target: Response time < 500ms")
    print(f"Endpoint: {endpoint}")
    print()
    
    # Test different time ranges
    test_cases = [
        {"hours": 24, "description": "24 hours (30min intervals)", "expected_points": "≤48"},
        {"hours": 168, "description": "7 days (2h intervals)", "expected_points": "≤84"},
        {"hours": 720, "description": "30 days (6h intervals)", "expected_points": "≤120"},
    ]
    
    all_results = []
    
    for i, test_case in enumerate(test_cases, 1):
        hours = test_case["hours"]
        description = test_case["description"]
        expected_points = test_case["expected_points"]
        
        print(f"📊 Test {i}: {description}")
        print("-" * 40)
        
        url = f"{base_url}{endpoint}?hours={hours}"
        
        try:
            # Measure total response time
            start_time = time.time()
            response = requests.get(url, timeout=15)
            end_time = time.time()
            
            total_response_time = (end_time - start_time) * 1000
            
            if response.status_code == 200:
                data = response.json()
                
                # Extract metrics
                summary_stats = data.get('summary_stats', {})
                query_time_ms = summary_stats.get('query_time_ms', 0)
                data_points = summary_stats.get('data_points', 0)
                optimization_applied = summary_stats.get('optimization_applied', False)
                performance_status = summary_stats.get('performance_status', 'Unknown')
                sample_interval = summary_stats.get('sample_interval_minutes', 'N/A')
                max_points = summary_stats.get('max_data_points', 'N/A')
                
                print(f"✅ SUCCESS")
                print(f"   Total Response Time: {total_response_time:.2f}ms")
                print(f"   Database Query Time: {query_time_ms:.2f}ms")
                print(f"   Data Points: {data_points} (expected {expected_points})")
                print(f"   Sample Interval: {sample_interval} minutes")
                print(f"   Max Points Limit: {max_points}")
                print(f"   Optimization Applied: {'✅' if optimization_applied else '❌'}")
                print(f"   Performance Status: {performance_status}")
                
                # Performance assessment
                if total_response_time < 200:
                    print(f"   🎉 EXCELLENT: Well under 500ms target!")
                    grade = "A+"
                elif total_response_time < 500:
                    print(f"   ✅ GOOD: Meets 500ms target")
                    grade = "A"
                elif total_response_time < 1000:
                    print(f"   ⚠️  ACCEPTABLE: Under 1s but above target")
                    grade = "B"
                else:
                    print(f"   ❌ SLOW: Exceeds performance targets")
                    grade = "C"
                
                # Data validation
                if data_points <= int(expected_points.replace('≤', '')):
                    print(f"   ✅ Data points within expected limit")
                else:
                    print(f"   ⚠️  More data points than expected")
                
                all_results.append({
                    'test': description,
                    'total_time': total_response_time,
                    'query_time': query_time_ms,
                    'data_points': data_points,
                    'grade': grade,
                    'success': True
                })
                
            else:
                print(f"❌ ERROR: HTTP {response.status_code}")
                print(f"   Response Time: {total_response_time:.2f}ms")
                print(f"   Error: {response.text[:200]}...")
                
                all_results.append({
                    'test': description,
                    'total_time': total_response_time,
                    'success': False,
                    'error': f"HTTP {response.status_code}"
                })
                
        except requests.exceptions.Timeout:
            print(f"❌ TIMEOUT: Request exceeded 15 seconds")
            all_results.append({
                'test': description,
                'success': False,
                'error': 'Timeout'
            })
        except requests.exceptions.ConnectionError:
            print(f"❌ CONNECTION ERROR: Cannot connect to {base_url}")
            print(f"   Start the API server: uvicorn backend.api_option_2_fastapi_fixed:app --host 0.0.0.0 --port 8000")
            return False
        except Exception as e:
            print(f"❌ ERROR: {e}")
            all_results.append({
                'test': description,
                'success': False,
                'error': str(e)
            })
        
        print()
    
    # Overall results
    successful_tests = [r for r in all_results if r.get('success', False)]
    
    if successful_tests:
        print("🎯 OVERALL PERFORMANCE SUMMARY")
        print("=" * 40)
        
        avg_total_time = sum(r['total_time'] for r in successful_tests) / len(successful_tests)
        avg_query_time = sum(r['query_time'] for r in successful_tests) / len(successful_tests)
        total_data_points = sum(r['data_points'] for r in successful_tests)
        
        print(f"Successful Tests: {len(successful_tests)}/{len(all_results)}")
        print(f"Average Total Response Time: {avg_total_time:.2f}ms")
        print(f"Average Database Query Time: {avg_query_time:.2f}ms")
        print(f"Total Data Points Returned: {total_data_points}")
        
        # Overall grade
        if avg_total_time < 200:
            overall_grade = "A+ 🎉"
            status = "EXCELLENT - Optimization successful!"
        elif avg_total_time < 500:
            overall_grade = "A ✅"
            status = "GOOD - Target achieved!"
        elif avg_total_time < 1000:
            overall_grade = "B ⚠️"
            status = "ACCEPTABLE - Consider further optimization"
        else:
            overall_grade = "C ❌"
            status = "NEEDS IMPROVEMENT - Optimization required"
        
        print(f"Overall Grade: {overall_grade}")
        print(f"Status: {status}")
        
        # Optimization verification
        optimization_working = all(r.get('success') and 'optimization_applied' in str(r) for r in all_results)
        print(f"Optimization Applied: {'✅ Yes' if optimization_working else '❌ No'}")
        
        print(f"\n💡 Key Improvements:")
        print(f"   • Eliminated expensive CTEs and cartesian products")
        print(f"   • Intelligent sampling (30min/2h/6h intervals)")
        print(f"   • Limited data points (48/84/120 max)")
        print(f"   • Single-pass query processing")
        print(f"   • Performance monitoring built-in")
        
        return avg_total_time < 500
    else:
        print("❌ No successful tests - check API server and database connection")
        return False

if __name__ == "__main__":
    print("Starting optimized events endpoint performance test...")
    success = test_events_performance()
    
    if success:
        print(f"\n🎉 OPTIMIZATION SUCCESS: Events endpoint meets performance targets!")
        sys.exit(0)
    else:
        print(f"\n⚠️  OPTIMIZATION NEEDED: Performance targets not met")
        sys.exit(1)
#!/usr/bin/env python3
"""
Performance test for the optimized /api/v1/atm/status/trends/overall/events endpoint

This script tests the endpoint performance to ensure it meets the <500ms target.
"""

import asyncio
import aiohttp
import time
import json
import sys
from datetime import datetime, timedelta
from statistics import mean, median

# Test configuration
API_BASE_URL = "http://localhost:8000"
ENDPOINT = "/api/v1/atm/status/trends/overall/events"
TEST_ITERATIONS = 10

async def test_endpoint_performance(session, hours, iteration):
    """Test a single endpoint call and measure performance"""
    start_time = time.time()
    
    try:
        url = f"{API_BASE_URL}{ENDPOINT}?hours={hours}"
        async with session.get(url) as response:
            end_time = time.time()
            response_time_ms = (end_time - start_time) * 1000
            
            if response.status == 200:
                data = await response.json()
                data_points = len(data.get('trends', []))
                query_time = data.get('summary_stats', {}).get('query_time_ms', 0)
                
                return {
                    'iteration': iteration,
                    'hours': hours,
                    'status': 'SUCCESS',
                    'response_time_ms': round(response_time_ms, 2),
                    'query_time_ms': query_time,
                    'data_points': data_points,
                    'sample_interval': data.get('summary_stats', {}).get('sample_interval_minutes', 'N/A')
                }
            else:
                return {
                    'iteration': iteration,
                    'hours': hours,
                    'status': 'ERROR',
                    'response_time_ms': round(response_time_ms, 2),
                    'error': f"HTTP {response.status}"
                }
                
    except Exception as e:
        end_time = time.time()
        response_time_ms = (end_time - start_time) * 1000
        return {
            'iteration': iteration,
            'hours': hours,
            'status': 'ERROR',
            'response_time_ms': round(response_time_ms, 2),
            'error': str(e)
        }

async def run_performance_tests():
    """Run comprehensive performance tests"""
    print("🚀 Testing optimized /api/v1/atm/status/trends/overall/events endpoint")
    print("=" * 70)
    
    # Test scenarios: different time ranges
    test_scenarios = [
        {'hours': 24, 'description': '24 hours (15min intervals)'},
        {'hours': 168, 'description': '7 days (1h intervals)'},
        {'hours': 720, 'description': '30 days (4h intervals)'},
    ]
    
    async with aiohttp.ClientSession() as session:
        all_results = []
        
        for scenario in test_scenarios:
            hours = scenario['hours']
            description = scenario['description']
            
            print(f"\n📊 Testing {description}")
            print("-" * 50)
            
            scenario_results = []
            
            # Run multiple iterations for each scenario
            for i in range(TEST_ITERATIONS):
                result = await test_endpoint_performance(session, hours, i + 1)
                scenario_results.append(result)
                
                status_icon = "✅" if result['status'] == 'SUCCESS' else "❌"
                print(f"{status_icon} Iteration {i+1}: {result['response_time_ms']}ms "
                      f"(Query: {result.get('query_time_ms', 'N/A')}ms, "
                      f"Points: {result.get('data_points', 'N/A')})")
                
                # Small delay between requests
                await asyncio.sleep(0.1)
            
            # Calculate statistics for this scenario
            successful_results = [r for r in scenario_results if r['status'] == 'SUCCESS']
            
            if successful_results:
                response_times = [r['response_time_ms'] for r in successful_results]
                query_times = [r['query_time_ms'] for r in successful_results if r.get('query_time_ms')]
                
                avg_response = mean(response_times)
                median_response = median(response_times)
                max_response = max(response_times)
                min_response = min(response_times)
                
                avg_query = mean(query_times) if query_times else 0
                
                print(f"\n📈 Results for {description}:")
                print(f"   Success Rate: {len(successful_results)}/{TEST_ITERATIONS} ({len(successful_results)/TEST_ITERATIONS*100:.1f}%)")
                print(f"   Average Response Time: {avg_response:.2f}ms")
                print(f"   Median Response Time: {median_response:.2f}ms")
                print(f"   Min/Max Response Time: {min_response:.2f}ms / {max_response:.2f}ms")
                print(f"   Average Query Time: {avg_query:.2f}ms")
                
                # Performance assessment
                if avg_response < 200:
                    print(f"   🎉 EXCELLENT: Well under 500ms target!")
                elif avg_response < 500:
                    print(f"   ✅ GOOD: Meets 500ms target")
                else:
                    print(f"   ⚠️  NEEDS IMPROVEMENT: Exceeds 500ms target")
                
                # Add to overall results
                all_results.extend(successful_results)
            else:
                print(f"   ❌ ALL REQUESTS FAILED for {description}")
        
        # Overall performance summary
        if all_results:
            print(f"\n🎯 OVERALL PERFORMANCE SUMMARY")
            print("=" * 50)
            
            all_response_times = [r['response_time_ms'] for r in all_results]
            all_query_times = [r['query_time_ms'] for r in all_results if r.get('query_time_ms')]
            
            overall_avg = mean(all_response_times)
            overall_median = median(all_response_times)
            overall_max = max(all_response_times)
            overall_min = min(all_response_times)
            
            print(f"Total Successful Requests: {len(all_results)}")
            print(f"Overall Average Response Time: {overall_avg:.2f}ms")
            print(f"Overall Median Response Time: {overall_median:.2f}ms")
            print(f"Overall Min/Max: {overall_min:.2f}ms / {overall_max:.2f}ms")
            
            if all_query_times:
                print(f"Average Database Query Time: {mean(all_query_times):.2f}ms")
            
            # Final assessment
            target_met = overall_avg < 500
            excellent_performance = overall_avg < 200
            
            if excellent_performance:
                print(f"\n🏆 OPTIMIZATION SUCCESS!")
                print(f"   ✅ Average response time ({overall_avg:.2f}ms) is EXCELLENT")
                print(f"   ✅ Well under the 500ms target")
                print(f"   ✅ Performance improvement achieved!")
            elif target_met:
                print(f"\n✅ OPTIMIZATION SUCCESS!")
                print(f"   ✅ Average response time ({overall_avg:.2f}ms) meets 500ms target")
                print(f"   ✅ Performance goal achieved!")
            else:
                print(f"\n⚠️  OPTIMIZATION NEEDED")
                print(f"   ❌ Average response time ({overall_avg:.2f}ms) exceeds 500ms target")
                print(f"   💡 Consider further optimizations")
            
            # Performance recommendations
            print(f"\n💡 RECOMMENDATIONS:")
            if overall_avg < 200:
                print(f"   • Performance is excellent - no changes needed")
                print(f"   • Consider enabling response caching for production")
            elif overall_avg < 500:
                print(f"   • Performance meets target - monitor in production")
                print(f"   • Consider database index optimization if needed")
            else:
                print(f"   • Apply database indexes from optimize_events_endpoint.sql")
                print(f"   • Consider reducing default time ranges")
                print(f"   • Implement response caching")
        
        else:
            print(f"\n❌ NO SUCCESSFUL REQUESTS - CHECK API SERVER")

if __name__ == "__main__":
    print("Starting performance test for events endpoint optimization...")
    print(f"Target: Response time < 500ms")
    print(f"API URL: {API_BASE_URL}{ENDPOINT}")
    print(f"Test iterations per scenario: {TEST_ITERATIONS}")
    
    try:
        asyncio.run(run_performance_tests())
    except KeyboardInterrupt:
        print(f"\n⏹️  Test interrupted by user")
    except Exception as e:
        print(f"\n❌ Test failed: {e}")
        sys.exit(1)
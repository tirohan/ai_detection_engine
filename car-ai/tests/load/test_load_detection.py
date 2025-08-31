import pytest
import asyncio
import time
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from typing import Dict, List
import httpx


@pytest.mark.load
class TestDetectionLoadTest:
    """Load testing for the detection endpoint."""
    
    BASE_URL = "http://localhost:8000"
    CONCURRENT_USERS = 5
    REQUESTS_PER_USER = 10
    
    @pytest.fixture
    def sample_detection_payload(self, sample_detection_images):
        """Create sample detection payload."""
        files = {}
        for view_tag, image_bytes in sample_detection_images.items():
            files[view_tag] = ("image.jpg", BytesIO(image_bytes), "image/jpeg")
        
        data = {"vin": "1HGBH41JXMN109186"}
        
        return data, files
    
    @pytest.fixture
    def auth_headers(self, valid_jwt_token):
        """Auth headers for requests."""
        return {"Authorization": valid_jwt_token}
    
    async def single_detection_request(
        self, 
        client: httpx.AsyncClient, 
        data: Dict, 
        files: Dict, 
        headers: Dict,
        user_id: int,
        request_id: int
    ) -> Dict:
        """Make a single detection request."""
        start_time = time.time()
        
        try:
            # Add unique VIN for each request to avoid idempotency
            unique_data = data.copy()
            unique_data["vin"] = f"1HGBH41JXMN10918{user_id}{request_id:02d}"
            
            response = await client.post(
                "/inspections/detect",
                data=unique_data,
                files=files,
                headers=headers,
                timeout=30.0
            )
            
            duration = time.time() - start_time
            
            return {
                "user_id": user_id,
                "request_id": request_id,
                "status_code": response.status_code,
                "duration": duration,
                "success": response.status_code == 200,
                "response_size": len(response.content) if response.content else 0
            }
            
        except Exception as e:
            duration = time.time() - start_time
            return {
                "user_id": user_id,
                "request_id": request_id,
                "status_code": 0,
                "duration": duration,
                "success": False,
                "error": str(e),
                "response_size": 0
            }
    
    async def simulate_user(
        self, 
        user_id: int, 
        data: Dict, 
        files: Dict, 
        headers: Dict
    ) -> List[Dict]:
        """Simulate a single user making multiple requests."""
        
        async with httpx.AsyncClient(base_url=self.BASE_URL) as client:
            tasks = []
            
            for request_id in range(self.REQUESTS_PER_USER):
                # Add small delay between requests from same user
                if request_id > 0:
                    await asyncio.sleep(0.1)
                
                task = self.single_detection_request(
                    client, data, files, headers, user_id, request_id
                )
                tasks.append(task)
            
            results = await asyncio.gather(*tasks, return_exceptions=True)
            
            # Filter out exceptions and convert to results
            user_results = []
            for i, result in enumerate(results):
                if isinstance(result, Exception):
                    user_results.append({
                        "user_id": user_id,
                        "request_id": i,
                        "status_code": 0,
                        "duration": 0,
                        "success": False,
                        "error": str(result),
                        "response_size": 0
                    })
                else:
                    user_results.append(result)
            
            return user_results
    
    @pytest.mark.asyncio
    async def test_concurrent_detection_load(
        self, 
        sample_detection_payload, 
        auth_headers
    ):
        """Test concurrent load on detection endpoint."""
        
        data, files = sample_detection_payload
        
        print(f"\n🔄 Starting load test:")
        print(f"   Concurrent users: {self.CONCURRENT_USERS}")
        print(f"   Requests per user: {self.REQUESTS_PER_USER}")
        print(f"   Total requests: {self.CONCURRENT_USERS * self.REQUESTS_PER_USER}")
        
        start_time = time.time()
        
        # Create tasks for concurrent users
        user_tasks = [
            self.simulate_user(user_id, data, files, auth_headers)
            for user_id in range(self.CONCURRENT_USERS)
        ]
        
        # Run all users concurrently
        user_results = await asyncio.gather(*user_tasks)
        
        total_duration = time.time() - start_time
        
        # Flatten results
        all_results = []
        for user_result in user_results:
            all_results.extend(user_result)
        
        # Analyze results
        total_requests = len(all_results)
        successful_requests = sum(1 for r in all_results if r["success"])
        failed_requests = total_requests - successful_requests
        
        durations = [r["duration"] for r in all_results if r["success"]]
        avg_duration = sum(durations) / len(durations) if durations else 0
        min_duration = min(durations) if durations else 0
        max_duration = max(durations) if durations else 0
        
        # Response time percentiles
        sorted_durations = sorted(durations)
        p50 = sorted_durations[len(sorted_durations)//2] if sorted_durations else 0
        p95 = sorted_durations[int(len(sorted_durations)*0.95)] if sorted_durations else 0
        p99 = sorted_durations[int(len(sorted_durations)*0.99)] if sorted_durations else 0
        
        requests_per_second = total_requests / total_duration if total_duration > 0 else 0
        
        # Print results
        print(f"\n📊 Load Test Results:")
        print(f"   Total Duration: {total_duration:.2f}s")
        print(f"   Total Requests: {total_requests}")
        print(f"   Successful: {successful_requests} ({successful_requests/total_requests*100:.1f}%)")
        print(f"   Failed: {failed_requests} ({failed_requests/total_requests*100:.1f}%)")
        print(f"   Requests/sec: {requests_per_second:.2f}")
        print(f"\n⏱️  Response Times:")
        print(f"   Average: {avg_duration:.3f}s")
        print(f"   Min: {min_duration:.3f}s") 
        print(f"   Max: {max_duration:.3f}s")
        print(f"   P50: {p50:.3f}s")
        print(f"   P95: {p95:.3f}s")
        print(f"   P99: {p99:.3f}s")
        
        # Print failed request details
        if failed_requests > 0:
            print(f"\n❌ Failed Request Details:")
            for result in all_results:
                if not result["success"]:
                    error = result.get("error", f"HTTP {result['status_code']}")
                    print(f"   User {result['user_id']} Request {result['request_id']}: {error}")
        
        # Test assertions - adjust thresholds based on requirements
        assert successful_requests > 0, "No successful requests"
        assert successful_requests / total_requests >= 0.95, f"Success rate too low: {successful_requests/total_requests*100:.1f}%"
        assert p95 < 10.0, f"P95 response time too high: {p95:.3f}s"
        assert avg_duration < 5.0, f"Average response time too high: {avg_duration:.3f}s"
    
    @pytest.mark.asyncio
    async def test_health_endpoint_load(self, auth_headers):
        """Test load on health endpoint (should be fast)."""
        
        print(f"\n🔄 Testing health endpoint load...")
        
        start_time = time.time()
        
        async with httpx.AsyncClient(base_url=self.BASE_URL) as client:
            tasks = [
                client.get("/healthz")
                for _ in range(100)
            ]
            
            responses = await asyncio.gather(*tasks, return_exceptions=True)
        
        total_duration = time.time() - start_time
        
        successful = sum(1 for r in responses if hasattr(r, 'status_code') and r.status_code == 200)
        failed = len(responses) - successful
        
        print(f"   Duration: {total_duration:.3f}s")
        print(f"   Requests: {len(responses)}")
        print(f"   Success: {successful}")
        print(f"   Failed: {failed}")
        print(f"   RPS: {len(responses)/total_duration:.1f}")
        
        # Health endpoint should be very fast and reliable
        assert successful >= 95, f"Health endpoint success rate too low: {successful}/100"
        assert total_duration < 5.0, f"Health endpoint load test too slow: {total_duration:.3f}s"


@pytest.mark.load
class TestIdempotencyLoadTest:
    """Test idempotency under load."""
    
    BASE_URL = "http://localhost:8000"
    
    @pytest.mark.asyncio
    async def test_idempotency_under_load(
        self, 
        sample_detection_payload, 
        auth_headers
    ):
        """Test that idempotency works correctly under concurrent load."""
        
        data, files = sample_detection_payload
        
        # Use same VIN and add idempotency key for all requests
        idempotency_key = "test-idempotency-key-123"
        headers_with_key = {
            **auth_headers,
            "Idempotency-Key": idempotency_key
        }
        
        print(f"\n🔄 Testing idempotency under load...")
        print(f"   Concurrent requests: 10")
        print(f"   Same VIN and Idempotency-Key for all")
        
        start_time = time.time()
        
        async with httpx.AsyncClient(base_url=self.BASE_URL) as client:
            # Make 10 identical concurrent requests
            tasks = [
                client.post(
                    "/inspections/detect",
                    data=data,
                    files=files,
                    headers=headers_with_key,
                    timeout=30.0
                )
                for _ in range(10)
            ]
            
            responses = await asyncio.gather(*tasks, return_exceptions=True)
        
        total_duration = time.time() - start_time
        
        successful_responses = [
            r for r in responses 
            if hasattr(r, 'status_code') and r.status_code == 200
        ]
        
        print(f"   Duration: {total_duration:.3f}s")
        print(f"   Successful responses: {len(successful_responses)}/10")
        
        if successful_responses:
            # All successful responses should have same inspection_id
            first_result = successful_responses[0].json()
            inspection_id = first_result["inspection_id"]
            
            print(f"   First inspection_id: {inspection_id}")
            
            # Check all responses have same inspection_id
            for i, response in enumerate(successful_responses):
                result = response.json()
                assert result["inspection_id"] == inspection_id, \
                    f"Response {i} has different inspection_id: {result['inspection_id']}"
                
                # At least some should be marked as idempotent
                # (first might not be if it's still processing when others arrive)
            
            idempotent_count = sum(
                1 for response in successful_responses
                if response.json().get("idempotent", False)
            )
            
            print(f"   Idempotent responses: {idempotent_count}/{len(successful_responses)}")
            
            # Most responses should be idempotent (allowing for race conditions)
            assert idempotent_count >= len(successful_responses) - 2, \
                "Too few idempotent responses - idempotency may not be working"
        
        assert len(successful_responses) >= 8, "Too many failed requests in idempotency test"
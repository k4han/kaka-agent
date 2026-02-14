
import concurrent.futures

import requests


def fetch(url):
    try:
        resp = requests.get(url, timeout=5)
        return f"Status: {resp.status_code}, Size: {len(resp.content)}"
    except Exception as e:
        return f"Error: {e}"

def test_main_thread():
    print("Testing main thread...")
    print(fetch("https://example.com"))

def test_thread_pool():
    print("\nTesting thread pool...")
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(fetch, "https://example.com")
        print(future.result())

if __name__ == "__main__":
    test_main_thread()
    test_thread_pool()

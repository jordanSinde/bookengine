from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.db import connection, connections


def run_concurrently(actions):
    barrier = Barrier(len(actions), timeout=15)

    def execute(action):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '10s'")
                cursor.execute("SET statement_timeout = '15s'")
                cursor.execute("SELECT pg_backend_pid()")
                pid = cursor.fetchone()[0]
            barrier.wait()
            return pid, action()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=len(actions)) as pool:
        futures = [pool.submit(execute, action) for action in actions]
        results = [future.result(timeout=30) for future in futures]
    assert len({pid for pid, _ in results}) == len(actions)
    return [result for _, result in results]

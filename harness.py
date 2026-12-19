"""Competition-required agent entrypoint.

The implementation lives in the `harness` package so teammate modules
(`intake`, `tools`, `verify`) can import without colliding with this file
when `serve.py` runs as `__main__`.
"""

from harness.loop import solve

__all__ = ["solve"]

if __name__ == "__main__":
    import taskbridge

    taskbridge.run(solve)

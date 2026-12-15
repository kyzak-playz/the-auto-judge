import os

import redis
import redis.asyncio as async_redis


def redis_url() -> str:
    return os.getenv("REDIS_URL", "redis://redis:6379/0")


def get_redis() -> redis.Redis:
    return redis.Redis.from_url(redis_url(), decode_responses=True)


def get_async_redis() -> async_redis.Redis:
    return async_redis.Redis.from_url(redis_url(), decode_responses=True)

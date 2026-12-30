"""PostgreSQL storage: saved trips, and a cache of place data so known cities work during outages."""

import logging
import os
from typing import Any, Optional
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool, PoolTimeout

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS trips (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    itinerary jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS place_cache (
    key text PRIMARY KEY,
    value jsonb NOT NULL,
    fetched_at timestamptz NOT NULL DEFAULT now()
);
DELETE FROM place_cache WHERE fetched_at < now() - interval '90 days';
"""

_pool: Optional[AsyncConnectionPool] = None


class DatabaseUnavailable(Exception):
    pass


async def connect() -> None:
    """Open the pool and create the tables. DATABASE_URL wins over the standard PG* variables."""
    global _pool
    url = os.environ.get("DATABASE_URL", "")
    if not url and not os.environ.get("PGHOST"):
        raise RuntimeError("Set DATABASE_URL to a PostgreSQL database. See the README.")
    pool = AsyncConnectionPool(url, min_size=1, max_size=5, timeout=5, open=False,
                               check=AsyncConnectionPool.check_connection)
    try:
        await pool.open(wait=True, timeout=30)
        async with pool.connection() as conn:
            # Two servers starting together must not create the tables at the same time.
            await conn.execute("SELECT pg_advisory_xact_lock(7380)")
            await conn.execute(SCHEMA)
    except BaseException:
        await pool.close()
        raise
    _pool = pool


async def close() -> None:
    global _pool
    if _pool:
        await _pool.close()
        _pool = None


async def _fetch(query: str, params: tuple) -> list[tuple]:
    try:
        async with _pool.connection() as conn:
            return await (await conn.execute(query, params)).fetchall()
    except (psycopg.Error, PoolTimeout) as e:
        raise DatabaseUnavailable(str(e)) from e


async def save_trip(itinerary: dict) -> str:
    rows = await _fetch("INSERT INTO trips (itinerary) VALUES (%s) RETURNING id::text", (Jsonb(itinerary),))
    return rows[0][0]


async def load_trip(trip_id: UUID) -> Optional[dict]:
    rows = await _fetch("SELECT itinerary || jsonb_build_object('id', id) FROM trips WHERE id = %s", (trip_id,))
    return rows[0][0] if rows else None


async def cache_get(keys: list[str]) -> dict[str, tuple[Any, bool]]:
    """Saved values by key, each with whether it is under a week old."""
    try:
        rows = await _fetch(
            "SELECT key, value, fetched_at > now() - interval '7 days' FROM place_cache WHERE key = ANY(%s)", (keys,))
    except DatabaseUnavailable as e:
        log.warning("Cache read failed: %s", e)
        return {}
    return {key: (value, fresh) for key, value, fresh in rows}


async def cache_put(values: dict[str, Any]) -> None:
    if not values:
        return
    try:
        # Sorted, so that two requests saving the same keys can't deadlock.
        await _fetch(
            """INSERT INTO place_cache (key, value) SELECT key, value FROM jsonb_each(%s) ORDER BY key
               ON CONFLICT (key) DO UPDATE SET value = excluded.value, fetched_at = now() RETURNING 1""",
            (Jsonb(values),))
    except DatabaseUnavailable as e:
        log.warning("Cache write failed: %s", e)

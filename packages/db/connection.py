"""Bounded, thread-safe PostgreSQL connection pool with pgvector & statement timeout."""

from __future__ import annotations

import os
import queue
import threading
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from dotenv import load_dotenv
from pgvector.psycopg import register_vector

from packages.core.config import get_settings

load_dotenv()


def _open_connection() -> psycopg.Connection:
    url = os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is missing. Add it to your .env file.")
    timeout_ms = get_settings().db_statement_timeout_ms
    conn = psycopg.connect(
        url,
        connect_timeout=5,
        options=f"-c statement_timeout={timeout_ms}",
    )
    register_vector(conn)
    return conn


class _BoundedPool:
    def __init__(self, max_size: int) -> None:
        self._max_size = max_size
        self._idle: queue.LifoQueue[psycopg.Connection] = queue.LifoQueue(
            maxsize=max_size
        )
        self._created = 0
        self._lock = threading.Lock()

    def acquire(self) -> psycopg.Connection:
        while True:
            try:
                conn = self._idle.get_nowait()
            except queue.Empty:
                break
            if not conn.closed and not conn.broken:
                return conn
            with self._lock:
                self._created = max(0, self._created - 1)

        with self._lock:
            if self._created < self._max_size:
                self._created += 1
                reserve = True
            else:
                reserve = False

        if reserve:
            try:
                return _open_connection()
            except Exception:
                with self._lock:
                    self._created = max(0, self._created - 1)
                raise

        conn = self._idle.get(timeout=10.0)
        if conn.closed or conn.broken:
            with self._lock:
                self._created = max(0, self._created - 1)
            return _open_connection()
        return conn

    def release(self, conn: psycopg.Connection) -> None:
        if conn.closed or conn.broken:
            with self._lock:
                self._created = max(0, self._created - 1)
            return
        try:
            if conn.info.transaction_status != psycopg.pq.TransactionStatus.IDLE:
                conn.rollback()
            self._idle.put_nowait(conn)
        except queue.Full:
            conn.close()
            with self._lock:
                self._created = max(0, self._created - 1)

    def active_count(self) -> int:
        """Checked-out connections: created minus idle-in-pool."""
        return max(0, self._created - self._idle.qsize())

    def pool_stats(self) -> dict[str, int]:
        return {
            "active": self.active_count(),
            "idle": self._idle.qsize(),
            "created": self._created,
            "max": self._max_size,
        }

    def close_all(self) -> None:
        while True:
            try:
                conn = self._idle.get_nowait()
                conn.close()
            except queue.Empty:
                break
        with self._lock:
            self._created = 0


_POOL: _BoundedPool | None = None
_POOL_LOCK = threading.Lock()


def get_pool() -> _BoundedPool:
    global _POOL
    with _POOL_LOCK:
        if _POOL is None:
            _POOL = _BoundedPool(max_size=get_settings().db_pool_size)
        return _POOL


def close_pool() -> None:
    global _POOL
    with _POOL_LOCK:
        if _POOL is not None:
            _POOL.close_all()
            _POOL = None


@contextmanager
def pooled_connection() -> Iterator[psycopg.Connection]:
    pool = get_pool()
    conn = pool.acquire()
    try:
        yield conn
    finally:
        pool.release(conn)


def get_connection() -> psycopg.Connection:
    """Direct single connection helper (kept for compatibility with scripts/tests)."""
    return _open_connection()

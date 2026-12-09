import os
import secrets
import string
import time
from contextlib import asynccontextmanager
from urllib.parse import urlparse

import psycopg
from psycopg.rows import dict_row
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field, field_validator
from redis import Redis
from redis.exceptions import RedisError

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://app:localdev@localhost:5432/shortener")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
BASE_URL = os.getenv("BASE_URL", "http://localhost:8000")
ALPHABET = string.ascii_letters + string.digits
redis_client = Redis.from_url(REDIS_URL, decode_responses=True)


def db():
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)


def init_db():
    for attempt in range(30):
        try:
            with db() as conn:
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS urls (
                        code VARCHAR(32) PRIMARY KEY,
                        original_url TEXT NOT NULL,
                        clicks BIGINT NOT NULL DEFAULT 0,
                        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    )
                """)
                conn.commit()
            return
        except psycopg.OperationalError:
            if attempt == 29:
                raise
            time.sleep(1)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="URL Shortener", version="1.0.0", lifespan=lifespan)


class ShortenRequest(BaseModel):
    url: str
    custom_code: str | None = Field(default=None, min_length=3, max_length=32)

    @field_validator("url")
    @classmethod
    def valid_http_url(cls, value):
        parsed = urlparse(value)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("Only valid http/https URLs are accepted")
        return value


def generate_code(length=7):
    return "".join(secrets.choice(ALPHABET) for _ in range(length))


def allow_request(request: Request) -> bool:
    # Simple fixed-window per-client limiter; proxy deployments must configure trusted client IP handling.
    client = request.client.host if request.client else "unknown"
    key = f"rate:{client}:{int(time.time() // 60)}"
    try:
        count = redis_client.incr(key)
        if count == 1:
            redis_client.expire(key, 65)
        return count <= 60
    except RedisError:
        # Fail open for local development; production policy should be explicit.
        return True


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/shorten", status_code=201)
def shorten(payload: ShortenRequest, request: Request):
    if not allow_request(request):
        raise HTTPException(status_code=429, detail="Rate limit exceeded")
    for attempt in range(5):
        code = payload.custom_code or generate_code()
        try:
            with db() as conn:
                conn.execute(
                    "INSERT INTO urls(code, original_url) VALUES (%s, %s)",
                    (code, payload.url),
                )
                conn.commit()
            return {"code": code, "short_url": f"{BASE_URL}/{code}", "original_url": payload.url}
        except psycopg.errors.UniqueViolation:
            if payload.custom_code:
                raise HTTPException(status_code=409, detail="Custom code already exists")
            if attempt == 4:
                raise HTTPException(status_code=503, detail="Could not allocate a unique code")
    raise HTTPException(status_code=503, detail="Could not allocate a unique code")


@app.get("/analytics/{code}")
def analytics(code: str):
    with db() as conn:
        row = conn.execute(
            "SELECT code, original_url, clicks, created_at FROM urls WHERE code=%s",
            (code,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Short URL not found")
    return dict(row)


@app.get("/{code}")
def redirect(code: str):
    original = None
    try:
        original = redis_client.get(f"url:{code}")
    except RedisError:
        pass
    if original is None:
        with db() as conn:
            row = conn.execute("SELECT original_url FROM urls WHERE code=%s", (code,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Short URL not found")
            original = row["original_url"]
        try:
            redis_client.setex(f"url:{code}", 300, original)
        except RedisError:
            pass
    with db() as conn:
        conn.execute("UPDATE urls SET clicks = clicks + 1 WHERE code=%s", (code,))
        conn.commit()
    return RedirectResponse(original, status_code=307)

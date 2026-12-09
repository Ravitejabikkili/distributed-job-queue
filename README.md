# Scalable URL Shortener

A containerized URL-shortening service built with **FastAPI**, **PostgreSQL**, and **Redis**. It features collision-safe short code generation, custom aliases, Redis read-through caching, click analytics, and fixed-window rate limiting.

## Features

- **Short URL Generation:** Generates cryptographically random 7-character Base62 codes (`secrets.choice`) or accepts user-defined `custom_code` aliases (3–32 characters).
- **Collision & Validation Handling:** Enforces `http`/`https` URL validation via Pydantic and database-level uniqueness with automatic retry on random code collisions (`409` on duplicate custom aliases).
- **Redis Read-Through Caching:** Caches short-code lookups for 5 minutes (`TTL = 300s`) to reduce database reads on hot redirects.
- **Click Analytics:** Tracks total redirect counts and creation timestamps per short URL.
- **Rate Limiting:** Fixed-window per-client rate limiter in Redis (60 requests/minute on `/shorten`).
- **Docker Compose Ready:** Spins up FastAPI, PostgreSQL 16, and Redis 7 with a single command.

## Tech Stack

- **API:** FastAPI + Uvicorn
- **Database:** PostgreSQL 16 (`psycopg` v3)
- **Cache & Rate Limiter:** Redis 7 (`redis-py`)
- **Validation:** Pydantic v2
- **Containerization:** Docker & Docker Compose

## Project Structure

```text
scalable-url-shortener/
├── app/
│   ├── __init__.py
│   └── main.py              # FastAPI app, DB init, Redis cache, rate limiter & routes
├── .gitignore
├── Dockerfile
├── LICENSE
├── docker-compose.yml       # API, PostgreSQL 16, and Redis 7 services
├── README.md
└── requirements.txt
```

## Getting Started

### Run with Docker Compose

```bash
git clone https://github.com/<your-username>/scalable-url-shortener.git
cd scalable-url-shortener
docker compose up --build
```

Interactive API documentation is available at `http://localhost:8000/docs`.

## API Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/health` | Health check returning `{"status": "ok"}` |
| `POST` | `/shorten` | Creates a short URL (`url`, optional `custom_code`) |
| `GET` | `/{code}` | Redirects (`307`) to the original URL and increments click count |
| `GET` | `/analytics/{code}` | Returns `code`, `original_url`, `clicks`, and `created_at` |

### Example Usage

```bash
# Create a short URL
curl -X POST "http://localhost:8000/shorten" \
  -H "Content-Type: application/json" \
  -d '{"url": "https://www.amazon.jobs/", "custom_code": null}'

# Follow redirect
curl -i "http://localhost:8000/<CODE>"

# View click analytics
curl "http://localhost:8000/analytics/<CODE>"
```

## Design Notes & Limitations

- **Database:** `urls` table is initialized automatically on startup with retry logic for container boot ordering.
- **Fail-Open Cache/Limiter:** Redis errors fall back gracefully to PostgreSQL so local development remains resilient.
- **Scope:** Built as a clean single-service reference architecture; production deployments would add authentication, abuse/domain filtering, Alembic migrations, and trusted proxy IP headers for rate limiting.

## License

This project is licensed under the [MIT License](LICENSE).

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Every value can be set as an environment variable prefixed with NEWSROUTER_."""

    model_config = SettingsConfigDict(env_prefix="NEWSROUTER_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://news:news@localhost:5432/news_router"

    worker_concurrency: int = 16
    worker_idle_seconds: float = 1.0
    schedule_every_seconds: float = 5.0
    # A running job whose lease expires is assumed dead and is handed to another worker, so
    # the lease must outlast the job timeout.
    job_timeout_seconds: float = 60.0
    job_lease_seconds: float = 90.0
    job_retention_days: int = 3

    # Polite spacing between two requests to the same host, across all workers.
    host_interval_seconds: float = 2.0
    fetch_timeout_seconds: float = 20.0
    max_feed_bytes: int = 5_000_000

    poll_min_seconds: int = 5 * 60
    poll_max_seconds: int = 60 * 60
    # Where the language model is kept, and how many CPU threads it may use.
    model_dir: str = str(Path.home() / ".cache" / "newsrouter")
    embed_threads: int = 2

    # Stories are deleted this long after their latest article.
    retention_days: int = 30

    signups: bool = True
    # Where visitors reach the site; used in links sent to phones.
    site_url: str = "http://localhost:3000"
    ntfy_url: str = "https://ntfy.sh"

    # Entries published longer ago than this are not stored.
    max_article_age_hours: int = 72


settings = Settings()

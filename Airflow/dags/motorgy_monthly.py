import html
import json
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from airflow.decorators import dag, task
from airflow.utils.email import send_email


APP_DIR = Path(
    os.environ.get("MOTORGY_APP_DIR", "/opt/boshamlan/motorgy-app")
).resolve()
SCRAPER_PYTHON = os.environ.get(
    "MOTORGY_SCRAPER_PYTHON",
    "/opt/boshamlan/motorgy-scraper-venv/bin/python",
)
NUM_PARTS = 4


def required_env(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def notify_failure(context: dict[str, Any]) -> None:
    recipients = [
        address.strip()
        for address in os.environ.get("MOTORGY_ALERT_EMAILS", "").split(",")
        if address.strip()
    ]
    if not recipients:
        return

    task_instance = context["task_instance"]
    task_id = html.escape(str(task_instance.task_id))
    log_url = html.escape(str(task_instance.log_url), quote=True)
    send_email(
        to=recipients,
        subject=f"[Airflow] Motorgy task failed: {task_instance.task_id}",
        html_content=(
            f"<p>Motorgy task <strong>{task_id}</strong> failed.</p>"
            f'<p><a href="{log_url}">View task log</a></p>'
        ),
    )


@dag(
    dag_id="motorgy_monthly_r2_pipeline",
    description="Scrape Motorgy listings in four page ranges and upload results to Cloudflare R2",
    schedule="0 1 1 * *",
    start_date=datetime(2025, 1, 1, tzinfo=timezone.utc),
    catchup=False,
    max_active_runs=1,
    default_args={
        "owner": "boshamlan",
        "retries": 1,
        "retry_delay": timedelta(minutes=10),
        "email_on_retry": False,
        "on_failure_callback": notify_failure,
    },
    tags=["motorgy", "cloudflare-r2"],
)
def motorgy_monthly_r2_pipeline():
    @task
    def detect_page_ranges() -> list[dict[str, int]]:
        result = subprocess.run(
            [
                SCRAPER_PYTHON,
                str(APP_DIR / "CF" / "get_page_ranges.py"),
                str(NUM_PARTS),
            ],
            cwd=APP_DIR,
            check=True,
            capture_output=True,
            text=True,
        )
        if result.stderr:
            print(result.stderr, end="")

        ranges = [
            page_range
            for page_range in json.loads(result.stdout)["ranges"]
            if page_range["start_page"] <= page_range["end_page"]
        ]
        if not ranges:
            raise RuntimeError("Page detection returned no ranges")
        return ranges

    @task(
        execution_timeout=timedelta(hours=12),
        max_active_tis_per_dag=NUM_PARTS,
    )
    def scrape_part(page_range: dict[str, int]) -> None:
        env = os.environ.copy()
        env.update(
            {
                "START_PAGE": str(page_range["start_page"]),
                "END_PAGE": str(page_range["end_page"]),
                "PART_LABEL": str(page_range["part"]),
                "CF_R2_ACCESS_KEY_ID": required_env(
                    "MOTORGY_CF_R2_ACCESS_KEY_ID"
                ),
                "CF_R2_SECRET_ACCESS_KEY": required_env(
                    "MOTORGY_CF_R2_SECRET_ACCESS_KEY"
                ),
                "CF_R2_ENDPOINT_URL": required_env("MOTORGY_CF_R2_ENDPOINT_URL"),
                "CF_R2_BUCKET_NAME": required_env("MOTORGY_CF_R2_BUCKET_NAME"),
                "REQUEST_DELAY_SECONDS": os.environ.get(
                    "MOTORGY_REQUEST_DELAY_SECONDS", "1.0"
                ),
            }
        )
        subprocess.run(
            [SCRAPER_PYTHON, str(APP_DIR / "CF" / "scrape_motorgy.py")],
            cwd=APP_DIR,
            env=env,
            check=True,
        )

    scrape_part.expand(page_range=detect_page_ranges())


motorgy_monthly_r2_pipeline()

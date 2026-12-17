# Add the Motorgy scraper to the existing Boshamlan Airflow VPS

This deploys Motorgy alongside the existing Boshamlan application. Both use the
existing Linux user `boshamlan`, Airflow installation, Airflow home, service,
and web UI. Motorgy's app files, scraper environment, and Cloudflare R2
credentials stay separate. The deployment only copies one new DAG into the
existing DAG folder; it does not replace the Boshamlan app or any existing DAG.

The Motorgy DAG detects the current listing-page count, maps it into four
scraper tasks, and runs monthly on the 1st at 01:00 UTC. With the documented
`SequentialExecutor`, the mapped tasks run one at a time.

## 1. Copy the Motorgy files from Windows

Open PowerShell in the repository root (`Wk5_Mot-`). Create an archive that
contains the Motorgy scraper, its requirements, and a copy of the DAG source:

```powershell
tar.exe -czf .\motorgy-airflow-files.tar.gz --exclude='.git' --exclude='.venv' --exclude='output' --exclude='__pycache__' --exclude='.env' --exclude='.env.*' Airflow CF requirements.txt
scp .\motorgy-airflow-files.tar.gz <ssh-user>@<vps-address>:/tmp/
```

Replace `<ssh-user>` and `<vps-address>` with the SSH username and VPS address.
Do not include `.env` files or commit Cloudflare credentials.

## 2. Install Motorgy without replacing Boshamlan files

Connect to the VPS and confirm the existing service account:

```bash
id boshamlan
```

Extract Motorgy into its own application directory:

```bash
sudo install -d -o boshamlan -g boshamlan /opt/boshamlan/motorgy-app
sudo tar -xzf /tmp/motorgy-airflow-files.tar.gz -C /opt/boshamlan/motorgy-app
sudo chown -R boshamlan:boshamlan /opt/boshamlan/motorgy-app
```

Copy only the Motorgy DAG file into the existing Airflow DAG folder. This adds
one file and leaves the existing DAGs in place:

```bash
sudo install -o boshamlan -g boshamlan -m 0640 \
  /opt/boshamlan/motorgy-app/Airflow/dags/motorgy_monthly.py \
  /opt/boshamlan/app/Airflow/dags/motorgy_monthly.py
rm /tmp/motorgy-airflow-files.tar.gz
```

The relevant paths will be:

```text
/opt/boshamlan/app/Airflow/dags/
  boshamlan_daily.py
  motorgy_monthly.py
/opt/boshamlan/motorgy-app/
  Airflow/dags/motorgy_monthly.py
  CF/get_page_ranges.py
  CF/scrape_motorgy.py
  requirements.txt
```

The existing Airflow DAG folder may contain other files; leave them in place.
If the existing deployment uses a DAG folder other than
`/opt/boshamlan/app/Airflow/dags`, copy the DAG into that configured folder.

## 3. Install a separate Motorgy scraper environment

Reuse the existing `boshamlan` Linux account, but do not use or replace the
existing Airflow virtual environment. Install the scraper dependencies in a
dedicated environment:

```bash
sudo -u boshamlan python3.11 -m venv /opt/boshamlan/motorgy-scraper-venv
sudo -u boshamlan /opt/boshamlan/motorgy-scraper-venv/bin/python -m pip install --upgrade pip
sudo -u boshamlan /opt/boshamlan/motorgy-scraper-venv/bin/python -m pip install \
  -r /opt/boshamlan/motorgy-app/requirements.txt
```

Python 3.11 matches the existing Airflow deployment. Install Python 3.11 and
its `venv` package on the VPS first if they are not available.

## 4. Add Motorgy-only R2 settings to the existing service environment

Append these variables to the existing `/etc/boshamlan-airflow.env` file. Do
not remove or change its Airflow or Boshamlan values:

```bash
sudoedit /etc/boshamlan-airflow.env
```

Add these new lines, replacing the R2 placeholders:

```dotenv
MOTORGY_APP_DIR=/opt/boshamlan/motorgy-app
MOTORGY_SCRAPER_PYTHON=/opt/boshamlan/motorgy-scraper-venv/bin/python
MOTORGY_CF_R2_ACCESS_KEY_ID=your-motorgy-r2-access-key-id
MOTORGY_CF_R2_SECRET_ACCESS_KEY=your-motorgy-r2-secret-access-key
MOTORGY_CF_R2_ENDPOINT_URL=https://your-account-id.r2.cloudflarestorage.com
MOTORGY_CF_R2_BUCKET_NAME=your-motorgy-bucket-name
MOTORGY_REQUEST_DELAY_SECONDS=1.0
MOTORGY_ALERT_EMAILS=
```

The DAG maps these Motorgy-only R2 values to the `CF_R2_*` variables expected
by `CF/scrape_motorgy.py` only in the scraper subprocess. The existing
Boshamlan R2 environment remains unchanged.

Keep the environment file private. Check its permissions without displaying
its contents:

```bash
sudo stat -c '%a %U:%G %n' /etc/boshamlan-airflow.env
```

It should remain readable by the `boshamlan` service account and not by other
users (the existing setup uses `640 root:boshamlan`).

## 5. Optionally configure failure email alerts

The Motorgy DAG sends failure emails to `MOTORGY_ALERT_EMAILS` when the setting
contains one or more comma-separated recipients. Leave it empty if alerts are
not needed. For Gmail, use an App Password rather than the account password.
Append these SMTP settings to the existing service environment if SMTP is not
already configured:

```dotenv
MOTORGY_ALERT_EMAILS=owner@example.com,ops@example.com
AIRFLOW__SMTP__SMTP_HOST=smtp.gmail.com
AIRFLOW__SMTP__SMTP_STARTTLS=True
AIRFLOW__SMTP__SMTP_SSL=False
AIRFLOW__SMTP__SMTP_USER=sender@gmail.com
AIRFLOW__SMTP__SMTP_PASSWORD=your-gmail-app-password
AIRFLOW__SMTP__SMTP_PORT=587
AIRFLOW__SMTP__SMTP_MAIL_FROM=sender@gmail.com
AIRFLOW__SMTP__SMTP_TIMEOUT=30
```

For another provider, change the host, port, TLS/SSL options, and sender
credentials as appropriate. Use STARTTLS with port 587 or SSL with port 465;
do not enable both. The callback sends an email after a task finally fails,
not on each retry. SMTP settings are Airflow-wide, so retain any settings
already used by the existing deployment.

## 6. Restart the existing Airflow service

No second Airflow installation, Airflow home, systemd service, or web UI is
needed. Restart the existing service so it receives the added environment
variables and discovers the new DAG:

```bash
sudo systemctl restart boshamlan-airflow.service
sudo systemctl status boshamlan-airflow.service
```

The Airflow UI and login remain the same. Continue using the existing SSH
tunnel, if applicable.

## 7. Confirm both DAGs are available

Check for import errors and list DAGs using the existing Airflow environment:

```bash
sudo -u boshamlan env \
  AIRFLOW_HOME=/opt/boshamlan/airflow \
  AIRFLOW__CORE__DAGS_FOLDER=/opt/boshamlan/app/Airflow/dags \
  /opt/boshamlan/airflow-venv/bin/airflow dags list-import-errors

sudo -u boshamlan env \
  AIRFLOW_HOME=/opt/boshamlan/airflow \
  AIRFLOW__CORE__DAGS_FOLDER=/opt/boshamlan/app/Airflow/dags \
  /opt/boshamlan/airflow-venv/bin/airflow dags list
```

The UI should show both `boshamlan_daily_r2_pipeline` and
`motorgy_monthly_r2_pipeline`. Trigger the Motorgy DAG manually once and
confirm page detection and the mapped scraper tasks succeed. Verify date-
partitioned JSON and Excel outputs in the Motorgy R2 bucket under
`motorgy/year=YYYY/month=MM/day=DD/`.

The existing GitHub Actions workflow also schedules the Motorgy scraper. If
switching to Airflow, disable that workflow's scheduled trigger to avoid
duplicate runs; manual GitHub Actions runs can remain available. The separate
R2 monitor workflow is independent and will not be automatically triggered by
an Airflow run.

## Notes

- Both DAGs use the same Airflow installation and service account, but
  Motorgy has its own app directory, scraper virtual environment, and R2
  credentials.
- The Motorgy scraper uploads JSON summaries, JSON listing payloads, and Excel
  files to R2. It does not currently upload listing images.
- With the existing `SequentialExecutor`, mapped Motorgy scraper tasks run
  one at a time. Parallel execution would require configuring the existing
  Airflow deployment with PostgreSQL and `LocalExecutor`.
- Keep `/etc/boshamlan-airflow.env` private, rotate any exposed R2 credentials,
  and never commit `.env` files.
- Respect the website's terms and use a request rate you are authorized to
  use.

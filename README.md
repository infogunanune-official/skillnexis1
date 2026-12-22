# Daily Digest and Productivity Tools

A Python standard-library CLI for a daily HTML email digest and four small
productivity tasks. The digest makes three public API requests: Hacker News
Algolia for headlines, Open-Meteo for current weather, and DummyJSON for a
quote. No API keys or third-party Python packages are needed.

## Daily email digest

Set SMTP settings as environment variables; never put credentials in the
source file:

```powershell
$env:SMTP_HOST = "smtp.example.com"
$env:SMTP_PORT = "465"
$env:SMTP_USERNAME = "your-account"
$env:SMTP_PASSWORD = "your-app-password"
$env:EMAIL_FROM = "digest@example.com"
$env:EMAIL_TO = "you@example.com"
```

Then run:

```powershell
python daily_digest.py digest --location "Kolkata" --latitude 22.5726 --longitude 88.3639
```

Port 465 uses SMTP over SSL; other configured ports use STARTTLS. Multiple
recipients can be comma-separated in `EMAIL_TO`. Coordinates default to New
York; set `WEATHER_LATITUDE` and `WEATHER_LONGITUDE` to change them without
command-line arguments. `WEATHER_LOCATION` controls the displayed location.
The `api-demo` command makes the same three API calls and prints parsed JSON
without sending email.

To send it automatically each day on Windows, create a daily task in Task
Scheduler. Set the action to start your Python executable with arguments
`C:\path\to\daily_digest.py digest --location "Kolkata" --latitude 22.5726 --longitude 88.3639`,
and set **Start in** to the folder containing `daily_digest.py`. Configure the
SMTP and weather environment variables for the Windows account that runs the
task, then use **Run** in Task Scheduler once to confirm delivery.

## Other commands

```powershell
python daily_digest.py csv-summary .\data.csv
python daily_digest.py prompts
python daily_digest.py organize .\Downloads
python daily_digest.py organize .\Downloads --apply
```

File organization is a dry run by default. `--apply` moves files into
lowercase extension folders (or `no_extension`); existing same-name files
receive a numbered suffix rather than being overwritten.

Run focused tests with:

```powershell
python -m unittest -v
```

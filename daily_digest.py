#!/usr/bin/env python3
"""Daily email digest and small productivity utilities."""

from __future__ import annotations

import argparse
import csv
import html
import json
import os
import re
import shutil
import smtplib
import statistics
import sys
from datetime import datetime
from email.message import EmailMessage
from email.utils import formatdate
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen


API_TIMEOUT_SECONDS = 15
DEFAULT_NEWS_COUNT = 5

PROMPTS = (
    ("Writing", "Write a [format] for [audience] about [topic]. Use a [tone] tone, keep it under [length], and end with [call to action]."),
    ("Summarization", "Summarize the text below for [audience] in [number] bullets. Preserve key facts, dates, and caveats; do not add information."),
    ("Learning", "Teach me [concept] as a beginner. Explain it in steps, define jargon, give one practical example, then ask me three questions to check understanding."),
    ("Coding", "Write a [language] function that [requirement]. Include input validation, clear errors, type hints, and focused tests. Explain complexity and assumptions."),
    ("Debugging", "Analyze this [language] error and code. Identify the root cause, show the smallest safe fix, and propose a test that reproduces the issue. Ask for missing context rather than guessing."),
    ("Research", "Compare [options] for [use case]. Use current, reputable sources; distinguish verified facts from uncertainty and finish with a recommendation and citations."),
    ("Planning", "Create a [duration] plan to achieve [goal] with [time/budget constraints]. Break it into measurable milestones, estimate effort, and identify risks and fallback actions."),
    ("Data analysis", "Analyze the attached [data format] to answer [question]. State cleaning assumptions, show the method, report key metrics, and flag limitations without inventing values."),
    ("Interview practice", "Act as an interviewer for a [role] position at [level]. Ask one question at a time, wait for my answer, then give specific feedback and a stronger example response."),
    ("Decision support", "Help me decide between [choice A] and [choice B] using [criteria]. Build a weighted comparison, state what would change the result, and list the next step."),
)


class APIError(RuntimeError):
    """Raised when an external API response cannot be used."""


def fetch_json(url: str) -> dict[str, Any]:
    request = Request(url, headers={"Accept": "application/json", "User-Agent": "DailyDigest/1.0"})
    try:
        with urlopen(request, timeout=API_TIMEOUT_SECONDS) as response:
            data = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        raise APIError(f"API returned HTTP {exc.code}: {urlparse(url).hostname}") from exc
    except (URLError, TimeoutError) as exc:
        raise APIError(f"Could not reach API {urlparse(url).hostname}: {exc}") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise APIError(f"API returned invalid JSON: {urlparse(url).hostname}") from exc
    if not isinstance(data, dict):
        raise APIError(f"API response was not a JSON object: {urlparse(url).hostname}")
    return data


def _safe_http_url(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None
    return value


def collect_digest(latitude: float, longitude: float, news_count: int = DEFAULT_NEWS_COUNT) -> dict[str, Any]:
    """Fetch news, weather, and a quote with exactly one request per API."""
    news_url = "https://hn.algolia.com/api/v1/search?" + urlencode(
        {"tags": "front_page", "hitsPerPage": news_count}
    )
    weather_url = "https://api.open-meteo.com/v1/forecast?" + urlencode(
        {
            "latitude": latitude,
            "longitude": longitude,
            "current": "temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m",
            "timezone": "auto",
        }
    )

    news_data = fetch_json(news_url)
    weather_data = fetch_json(weather_url)
    quote_data = fetch_json("https://dummyjson.com/quotes/random")

    hits = news_data.get("hits")
    current = weather_data.get("current")
    if not isinstance(hits, list) or not isinstance(current, dict):
        raise APIError("News or weather API returned an unexpected response shape.")
    quote = quote_data
    if not isinstance(quote.get("quote"), str) or not isinstance(quote.get("author"), str):
        raise APIError("Quote API returned an unexpected response shape.")

    headlines = []
    for hit in hits[:news_count]:
        if not isinstance(hit, dict):
            continue
        title = hit.get("title") or hit.get("story_title")
        link = _safe_http_url(hit.get("url") or hit.get("story_url"))
        if isinstance(title, str) and title.strip():
            headlines.append({"title": title.strip(), "url": link})

    required_weather_fields = ("temperature_2m", "apparent_temperature", "weather_code")
    if any(field not in current for field in required_weather_fields):
        raise APIError("Weather API omitted one or more required current-weather fields.")

    return {
        "date": datetime.now().astimezone().strftime("%A, %B %d, %Y"),
        "headlines": headlines,
        "weather": current,
        "quote": quote,
    }


def _weather_description(code: Any) -> str:
    descriptions = {
        0: "Clear sky",
        1: "Mainly clear",
        2: "Partly cloudy",
        3: "Overcast",
        45: "Fog",
        48: "Depositing rime fog",
        51: "Light drizzle",
        53: "Moderate drizzle",
        55: "Dense drizzle",
        61: "Slight rain",
        63: "Moderate rain",
        65: "Heavy rain",
        71: "Slight snow",
        73: "Moderate snow",
        75: "Heavy snow",
        80: "Rain showers",
        81: "Moderate rain showers",
        82: "Violent rain showers",
        95: "Thunderstorm",
        96: "Thunderstorm with hail",
        99: "Thunderstorm with heavy hail",
    }
    return descriptions.get(code, "Current conditions")


def render_html(digest: dict[str, Any], location: str) -> str:
    weather = digest["weather"]
    headline_items = []
    for headline in digest["headlines"]:
        title = html.escape(headline["title"])
        url = _safe_http_url(headline.get("url"))
        if url:
            headline_items.append(
                f'<li style="margin:0 0 12px"><a href="{html.escape(url, quote=True)}" '
                f'style="color:#2457c5;text-decoration:none">{title}</a></li>'
            )
        else:
            headline_items.append(f'<li style="margin:0 0 12px">{title}</li>')
    headlines_html = "\n".join(headline_items) or "<li>No headlines available today.</li>"
    temp = html.escape(str(weather["temperature_2m"]))
    feels_like = html.escape(str(weather["apparent_temperature"]))
    humidity = html.escape(str(weather.get("relative_humidity_2m", "—")))
    wind = html.escape(str(weather.get("wind_speed_10m", "—")))
    condition = html.escape(_weather_description(weather["weather_code"]))
    quote_text = html.escape(digest["quote"]["quote"])
    quote_author = html.escape(digest["quote"]["author"])
    return f"""<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Your Daily Digest</title></head>
<body style="margin:0;background:#f3f5f9;font-family:Arial,Helvetica,sans-serif;color:#20283a">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#f3f5f9;padding:24px 12px">
<tr><td align="center">
<table role="presentation" width="600" cellspacing="0" cellpadding="0" style="max-width:600px;width:100%;background:#fff;border-radius:12px;overflow:hidden">
<tr><td style="padding:28px 32px;background:#243b80;color:#fff">
<h1 style="margin:0;font-size:26px">Your Daily Digest</h1>
<p style="margin:8px 0 0;color:#e3e9ff">{html.escape(digest["date"])}</p></td></tr>
<tr><td style="padding:24px 32px 8px"><h2 style="font-size:19px;margin:0 0 12px">Weather · {html.escape(location)}</h2>
<p style="margin:0;line-height:1.7">{condition} · {temp}° · feels like {feels_like}°<br>
Humidity: {humidity}% · Wind: {wind} km/h</p></td></tr>
<tr><td style="padding:18px 32px 8px"><h2 style="font-size:19px;margin:0 0 12px">Top headlines</h2>
<ol style="padding-left:22px;margin:0;line-height:1.5">{headlines_html}</ol></td></tr>
<tr><td style="padding:18px 32px 28px"><h2 style="font-size:19px;margin:0 0 12px">A little inspiration</h2>
<blockquote style="margin:0;padding:14px 18px;border-left:3px solid #536fd0;background:#f5f7ff;line-height:1.6">
“{quote_text}”<br><strong>— {quote_author}</strong></blockquote></td></tr>
</table></td></tr></table></body></html>"""


def render_plain(digest: dict[str, Any], location: str) -> str:
    weather = digest["weather"]
    lines = [
        f"Your Daily Digest — {digest['date']}",
        "",
        f"Weather in {location}: {_weather_description(weather['weather_code'])}, "
        f"{weather['temperature_2m']}° (feels like {weather['apparent_temperature']}°)",
        "",
        "Top headlines:",
    ]
    lines.extend(
        f"- {headline['title']}" + (f" — {headline['url']}" if headline.get("url") else "")
        for headline in digest["headlines"]
    )
    if not digest["headlines"]:
        lines.append("- No headlines available today.")
    lines.extend(("", f'“{digest["quote"]["quote"]}” — {digest["quote"]["author"]}'))
    return "\n".join(lines)


def send_email(subject: str, plain_body: str, html_body: str) -> None:
    required = ("SMTP_HOST", "SMTP_USERNAME", "SMTP_PASSWORD", "EMAIL_FROM", "EMAIL_TO")
    missing = [key for key in required if not os.environ.get(key)]
    if missing:
        raise ValueError("Missing email configuration: " + ", ".join(missing))

    host = os.environ["SMTP_HOST"]
    port = int(os.environ.get("SMTP_PORT", "465"))
    sender = os.environ["EMAIL_FROM"]
    recipients = [address.strip() for address in os.environ["EMAIL_TO"].split(",") if address.strip()]
    if not recipients:
        raise ValueError("EMAIL_TO must contain at least one recipient.")

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = sender
    message["To"] = ", ".join(recipients)
    message["Date"] = formatdate(localtime=True)
    message.set_content(plain_body)
    message.add_alternative(html_body, subtype="html")

    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=20) as server:
            server.login(os.environ["SMTP_USERNAME"], os.environ["SMTP_PASSWORD"])
            server.send_message(message)
    else:
        with smtplib.SMTP(host, port, timeout=20) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(os.environ["SMTP_USERNAME"], os.environ["SMTP_PASSWORD"])
            server.send_message(message)


def summarize_csv(path: Path) -> str:
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if not reader.fieldnames:
            raise ValueError("CSV file must include a header row.")
        rows = list(reader)

    lines = [f"CSV summary: {path}", f"Rows: {len(rows)}", f"Columns: {len(reader.fieldnames)}", ""]
    for column in reader.fieldnames:
        values = [row.get(column, "") or "" for row in rows]
        present = [value.strip() for value in values if value.strip()]
        numeric = []
        for value in present:
            try:
                number = float(value.replace(",", ""))
            except ValueError:
                numeric = []
                break
            if not (number == number and abs(number) != float("inf")):
                numeric = []
                break
            numeric.append(number)
        lines.append(f"{column}: {len(present)} filled, {len(values) - len(present)} missing")
        if numeric and len(numeric) == len(present):
            lines.append(
                f"  Numeric: min {min(numeric):g}, max {max(numeric):g}, "
                f"mean {statistics.mean(numeric):g}"
            )
        elif present:
            unique_count = len(set(present))
            lines.append(f"  Distinct values: {unique_count}")
    return "\n".join(lines)


def organize_files(folder: Path, apply_changes: bool = False) -> list[tuple[Path, Path]]:
    if not folder.is_dir():
        raise ValueError(f"Not a directory: {folder}")
    plan = []
    for source in sorted(folder.iterdir(), key=lambda item: item.name.lower()):
        if not source.is_file():
            continue
        extension = source.suffix.lower().lstrip(".")
        category = extension if re.fullmatch(r"[a-z0-9_-]+", extension or "") else "no_extension"
        destination_dir = folder / category
        destination = destination_dir / source.name
        index = 2
        while destination.exists() or any(target == destination for _, target in plan):
            destination = destination_dir / f"{source.stem} ({index}){source.suffix}"
            index += 1
        plan.append((source, destination))
    if apply_changes:
        for source, destination in plan:
            destination.parent.mkdir(exist_ok=True)
            shutil.move(str(source), str(destination))
    return plan


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Daily digest and productivity tools.")
    commands = parser.add_subparsers(dest="command", required=True)

    digest = commands.add_parser("digest", help="Fetch news, weather, and a quote; email the digest.")
    digest.add_argument("--location", default=os.environ.get("WEATHER_LOCATION", "Your location"))
    digest.add_argument("--latitude", type=float, default=float(os.environ.get("WEATHER_LATITUDE", "40.7128")))
    digest.add_argument("--longitude", type=float, default=float(os.environ.get("WEATHER_LONGITUDE", "-74.0060")))
    digest.add_argument("--news-count", type=int, default=DEFAULT_NEWS_COUNT)
    digest.add_argument("--subject", default="Your Daily Digest")

    csv_command = commands.add_parser("csv-summary", help="Summarize a CSV file.")
    csv_command.add_argument("file", type=Path)

    commands.add_parser("api-demo", help="Make and parse three public API requests.")

    commands.add_parser("prompts", help="Print a 10-task prompt engineering cheat sheet.")

    organize = commands.add_parser("organize", help="Sort files into extension-named folders.")
    organize.add_argument("folder", type=Path)
    organize.add_argument("--apply", action="store_true", help="Move files (default is a dry run).")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.command in ("digest", "api-demo"):
            digest = collect_digest(
                args.latitude if args.command == "digest" else 40.7128,
                args.longitude if args.command == "digest" else -74.0060,
                args.news_count if args.command == "digest" else DEFAULT_NEWS_COUNT,
            )
            if args.command == "api-demo":
                print(json.dumps(digest, indent=2, ensure_ascii=False))
            else:
                html_body = render_html(digest, args.location)
                send_email(args.subject, render_plain(digest, args.location), html_body)
                print("Daily digest sent.")
        elif args.command == "csv-summary":
            print(summarize_csv(args.file))
        elif args.command == "prompts":
            for number, (task, prompt) in enumerate(PROMPTS, start=1):
                print(f"{number}. {task}\n   {prompt}")
        elif args.command == "organize":
            plan = organize_files(args.folder, args.apply)
            for source, destination in plan:
                print(f"{source.name} -> {destination.relative_to(args.folder)}")
            print("Files moved." if args.apply else "Dry run only. Re-run with --apply to move files.")
        return 0
    except (APIError, OSError, ValueError, smtplib.SMTPException) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

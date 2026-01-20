import csv
import json
import os
import urllib.parse
import urllib.request
import urllib.error
from datetime import datetime, timedelta, timezone


ENV_KEYS = ("AIRTABLE_TOKEN",)
BASE_ID_KEY = "AIRTABLE_BASE_ID"
REQUESTS_TABLE = "Requests"
CONSULTANTS_TABLE = "Consultants"


def load_env_value(key: str, env_path: str) -> str | None:
    if key in os.environ and os.environ[key].strip():
        return os.environ[key].strip()

    if not os.path.exists(env_path):
        return None

    with open(env_path, "r", encoding="utf-8") as handle:
        for raw_line in handle:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, value = line.split("=", 1)
            if name.strip() != key:
                continue
            value = value.strip().strip('"').strip("'")
            return value
    return None


def airtable_get(url: str, token: str) -> dict:
    request = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request) as response:
            payload = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        error_body = exc.read().decode("utf-8") if exc.fp else ""
        message = f"HTTP {exc.code} for {url}"
        if error_body:
            message = f"{message}\n{error_body}"
        raise SystemExit(message) from exc
    return json.loads(payload)


def fetch_all_records(base_id: str, table_name: str, token: str) -> list[dict]:
    encoded_table = urllib.parse.quote(table_name, safe="")
    records: list[dict] = []
    offset = None
    while True:
        url = f"https://api.airtable.com/v0/{base_id}/{encoded_table}?pageSize=100"
        if offset:
            url += f"&offset={urllib.parse.quote(offset)}"
        payload = airtable_get(url, token)
        records.extend(payload.get("records", []))
        offset = payload.get("offset")
        if not offset:
            break
    return records


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    cleaned = value.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(cleaned)
    except ValueError:
        return None


def summarize_weekly_report(
    requests: list[dict],
    consultants: dict[str, str],
    week_start: datetime,
    week_end: datetime,
) -> dict:
    new_requests = 0
    closed_requests = 0
    processing_times: list[float] = []
    closed_by_consultant: dict[str, int] = {}
    open_requests = 0
    taken_times: list[float] = []

    for record in requests:
        fields = record.get("fields", {})
        created_at = parse_iso(fields.get("Created At"))
        closed_at = parse_iso(fields.get("Closed At"))
        taken_at = parse_iso(fields.get("Taken At"))
        status = fields.get("Status")
        assigned = fields.get("Assigned Consultant", [])

        if created_at and week_start <= created_at < week_end:
            new_requests += 1

        if status == "Closed":
            if closed_at and week_start <= closed_at < week_end:
                closed_requests += 1
                if created_at:
                    processing_times.append((closed_at - created_at).total_seconds() / 3600)
                for consultant_id in assigned or []:
                    closed_by_consultant[consultant_id] = (
                        closed_by_consultant.get(consultant_id, 0) + 1
                    )
        else:
            open_requests += 1

        if created_at and taken_at:
            taken_times.append((taken_at - created_at).total_seconds() / 3600)

    avg_processing = sum(processing_times) / len(processing_times) if processing_times else None
    avg_time_to_take = sum(taken_times) / len(taken_times) if taken_times else None

    top_consultants = sorted(
        closed_by_consultant.items(), key=lambda item: item[1], reverse=True
    )[:3]

    top_consultants_named = [
        {"consultant": consultants.get(cid, cid), "closed_requests": count}
        for cid, count in top_consultants
    ]

    report = {
        "period_start": week_start.isoformat(),
        "period_end": week_end.isoformat(),
        "new_requests": new_requests,
        "closed_requests": closed_requests,
        "average_processing_time_hours": round(avg_processing, 2) if avg_processing else None,
        "top_consultants_by_closed_requests": top_consultants_named,
        "open_requests": open_requests,
        "average_time_to_take_hours": round(avg_time_to_take, 2) if avg_time_to_take else None,
    }
    return report


def save_report_json(report: dict, output_path: str) -> None:
    with open(output_path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)


def save_report_csv(report: dict, output_path: str) -> None:
    with open(output_path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["metric", "value"])
        writer.writerow(["period_start", report["period_start"]])
        writer.writerow(["period_end", report["period_end"]])
        writer.writerow(["new_requests", report["new_requests"]])
        writer.writerow(["closed_requests", report["closed_requests"]])
        writer.writerow(["average_processing_time_hours", report["average_processing_time_hours"]])
        writer.writerow(["open_requests", report["open_requests"]])
        writer.writerow(["average_time_to_take_hours", report["average_time_to_take_hours"]])
        top_list = report["top_consultants_by_closed_requests"]
        writer.writerow(["top_consultants", json.dumps(top_list)])


def main() -> None:
    env_path = os.path.join(os.path.dirname(__file__), ".env")
    token = None
    for key in ENV_KEYS:
        token = load_env_value(key, env_path)
        if token:
            break
    if not token:
        keys_list = ", ".join(ENV_KEYS)
        raise SystemExit(f"Missing {keys_list} in environment or .env")
    if token.lower().startswith("bearer "):
        token = token.split(" ", 1)[1].strip()

    base_id = load_env_value(BASE_ID_KEY, env_path)
    if not base_id:
        raise SystemExit(f"Missing {BASE_ID_KEY} in environment or .env")

    requests_records = fetch_all_records(base_id, REQUESTS_TABLE, token)
    consultant_records = fetch_all_records(base_id, CONSULTANTS_TABLE, token)
    consultants = {
        record.get("id"): record.get("fields", {}).get("Name", record.get("id"))
        for record in consultant_records
    }

    now = datetime.now(timezone.utc)
    week_start = (now - timedelta(days=now.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    report = summarize_weekly_report(requests_records, consultants, week_start, now)

    json_path = os.path.join(os.path.dirname(__file__), "weekly_report.json")
    csv_path = os.path.join(os.path.dirname(__file__), "weekly_report.csv")
    save_report_json(report, json_path)
    save_report_csv(report, csv_path)

    print(f"Report saved to {json_path} and {csv_path}.")


if __name__ == "__main__":
    main()

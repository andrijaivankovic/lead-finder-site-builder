import argparse
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote, quote_plus, urlparse

from dotenv import dotenv_values

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_brief
import check_site
import deploy_site
import find_stock_photos
import lead_search
import lead_store
import outreach_log

ROOT = lead_search.ROOT
CODE = Path(__file__).resolve().parent.parent
COMMAND_FILE = "commands/autopilot.md"
MESSAGES_FILE = "outreach.md"
MESSAGE_HEADINGS = ["Email", "Viber or WhatsApp", "Instagram"]
CHECK_PROMPT = "Reply with the single word OK."
DESKTOP_COPIES = "Library/Application Support/Claude/claude-code"
POLL_SECONDS = 1.0
STOP_POLL_SECONDS = 0.3
SKIPPED_EVENT = '{"type":"user"'
TOKEN_VARIABLE = "CLAUDE_CODE_OAUTH_TOKEN"

REGIONS = {
    "us": "United States",
    "english": "English-speaking countries",
    "europe": "Europe",
    "world": "Anywhere in the list",
}

STACKS = {
    "plain": {"name": "Plain HTML, CSS and JavaScript", "needs_a_build": False},
    "astro": {"name": "Astro, built to static files", "needs_a_build": True},
    "vite": {"name": "Vite, built to static files", "needs_a_build": True},
}

SITE_FLAGS = ["faq", "careers", "show_reviews", "animations", "ai_media"]
RUN_FLAGS = ["only_without_website", "require_phone", "require_email", "deploy"]
BUILDER_FIELDS = ["command", "model", "timeout_minutes", "parallel", "effort", "session_limit_percent", "weekly_limit_percent"]
PLAN_LIMITS = {"five_hour": "session_limit_percent", "seven_day": "weekly_limit_percent"}
PLAN_WINDOW_NAMES = {"five_hour": "five-hour session", "seven_day": "weekly limit"}
EFFORTS = {
    "": "Claude Code's own default",
    "low": "Low",
    "medium": "Medium",
    "high": "High",
    "xhigh": "Extra high",
    "max": "Max",
}
ACTIVE_STATES = {"searching", "building"}
UNFINISHED_STATES = {"paused", "stopped", "waiting", "photos", "building"}
CONTINUABLE_RUNS = {"interrupted", "stopped", "failed", "done"}

UNATTENDED = """You are running unattended. The autopilot in the lead-finder browser page
started you, nobody reads this session while it runs, and nobody will answer a
question. Never ask one: wherever the instructions below would ask, take the
default they name.

`{{venv python}}` is `{python}` here. Only these work: reading any file, writing
files inside {output} and inside {scratch}, and running `{python} scripts/...`.
Everything else is refused, so do not try other commands. There is no browser
and no web access.
"""

RESUME_PROMPT = """The autopilot stopped you partway through, because the Claude plan reached
the share it leaves free for the person who owns it. That limit has reset now.
Carry on with the same task from where you stopped: look at what is already in
the business folder, keep what is finished, and do the steps that are left,
exactly as the instructions you were given say. Nobody will answer a question,
so ask none.
"""


class AutopilotError(Exception):
    pass


class PhotosBusy(AutopilotError):
    pass


def settings_file(root=None):
    return lead_store.data_dir(root or ROOT) / "autopilot_settings.json"


def _read_json(path):
    path = Path(path)
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return {}


def _write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def options(settings=None, root=None):
    settings = settings or lead_search.load_settings()
    merged = json.loads(json.dumps(settings["autopilot"]))
    return lead_search.merge_settings(merged, _read_json(settings_file(root)))


def _whole(value, low, high, label):
    if isinstance(value, bool):
        raise AutopilotError("{} has to be a whole number.".format(label))
    try:
        number = int(str(value).strip())
    except ValueError:
        raise AutopilotError("{} has to be a whole number, not {}.".format(label, value))
    if number < low:
        raise AutopilotError("{} has to be at least {}, not {}.".format(label, low, number))
    if high is not None and number > high:
        raise AutopilotError("{} has to be between {} and {}, not {}.".format(label, low, high, number))
    return number


def _flag(value, label):
    if not isinstance(value, bool):
        raise AutopilotError("{} has to be on or off.".format(label))
    return value


def _text(value, longest, label, required=False):
    if not isinstance(value, str):
        raise AutopilotError("{} has to be text.".format(label))
    value = value.strip()
    if required and not value:
        raise AutopilotError("{} cannot be empty.".format(label))
    if len(value) > longest:
        raise AutopilotError("{} can be at most {} characters.".format(label, longest))
    return value


def _trades(value):
    if not isinstance(value, list):
        raise AutopilotError("The trades have to be a list.")
    cleaned = []
    for item in value:
        trade = _text(item, 40, "A trade", required=True)
        if trade.lower() not in [known.lower() for known in cleaned]:
            cleaned.append(trade)
    if not cleaned:
        raise AutopilotError("Pick at least one trade for the random choice.")
    return cleaned


def clean(payload, current):
    payload = payload or {}
    result = json.loads(json.dumps(current))

    if "sites_per_run" in payload:
        result["sites_per_run"] = _whole(payload["sites_per_run"], 1, None, "Sites per run")
    if "search_limit" in payload:
        result["search_limit"] = _whole(payload["search_limit"], 10, None, "Businesses to look through")
    if "sites_per_search" in payload:
        result["sites_per_search"] = _whole(payload["sites_per_search"], 1, None, "Sites from one search in a mixed run")
    for key in RUN_FLAGS:
        if key in payload:
            result[key] = _flag(payload[key], key)
    if "cities_from" in payload:
        if payload["cities_from"] not in REGIONS:
            raise AutopilotError("Random cities come from one of: {}.".format(", ".join(REGIONS)))
        result["cities_from"] = payload["cities_from"]
    if "trades" in payload:
        result["trades"] = _trades(payload["trades"])

    site = payload.get("site") or {}
    for key in SITE_FLAGS:
        if key in site:
            result["site"][key] = _flag(site[key], key)
    if "language" in site:
        result["site"]["language"] = _text(site["language"], 40, "The site language", required=True)
    if "stack" in site:
        if site["stack"] not in STACKS:
            raise AutopilotError("The stack is one of: {}.".format(", ".join(STACKS)))
        result["site"]["stack"] = site["stack"]
    if "style" in site:
        result["site"]["style"] = _text(site["style"], 300, "The style note")

    builder = payload.get("builder") or {}
    if "command" in builder:
        result["builder"]["command"] = _text(builder["command"], 500, "The Claude Code command")
    if "model" in builder:
        result["builder"]["model"] = _text(builder["model"], 100, "The model")
    if "timeout_minutes" in builder:
        result["builder"]["timeout_minutes"] = _whole(builder["timeout_minutes"], 5, 240, "The time limit")
    if "parallel" in builder:
        result["builder"]["parallel"] = _whole(builder["parallel"], 1, None, "Sites built at the same time")
    if "session_limit_percent" in builder:
        result["builder"]["session_limit_percent"] = _whole(
            builder["session_limit_percent"], 10, 100, "The share of the five-hour session"
        )
    if "weekly_limit_percent" in builder:
        result["builder"]["weekly_limit_percent"] = _whole(
            builder["weekly_limit_percent"], 10, 100, "The share of the weekly limit"
        )
    if "effort" in builder:
        if builder["effort"] not in EFFORTS:
            raise AutopilotError("The effort is one of: {}.".format(", ".join(name for name in EFFORTS if name)))
        result["builder"]["effort"] = builder["effort"]

    return result


def save(payload, settings=None, root=None):
    cleaned = clean(payload, options(settings, root))
    stored = {
        "sites_per_run": cleaned["sites_per_run"],
        "search_limit": cleaned["search_limit"],
        "sites_per_search": cleaned["sites_per_search"],
        "cities_from": cleaned["cities_from"],
        "trades": cleaned["trades"],
        "site": cleaned["site"],
        "builder": {key: cleaned["builder"][key] for key in BUILDER_FIELDS},
    }
    stored.update({key: cleaned[key] for key in RUN_FLAGS})
    _write_json(settings_file(root), stored)
    return cleaned


def cities_in(region, opts):
    every = [dict(city) for city in opts["cities"]]
    if region == "us":
        return [city for city in every if city["country"] == "United States"]
    if region == "english":
        return [city for city in every if city["language"] == "English"]
    if region == "europe":
        return [city for city in every if city["region"] == "europe"]
    return every


def random_city(opts, rng=None):
    pool = cities_in(opts["cities_from"], opts)
    if not pool:
        raise AutopilotError("autopilot.cities in config.yaml has no city for {}.".format(opts["cities_from"]))
    return (rng or random).choice(pool)


def resolve_city(text, opts):
    wanted = lead_store.to_slug(text or "", "")
    if not wanted:
        raise AutopilotError("Type a city, or pick a random one.")
    for city in opts["cities"]:
        names = [city["name"]] + list(city.get("aliases") or [])
        if any(lead_store.to_slug(name, "") == wanted for name in names):
            return dict(city)
    return {"name": text.strip(), "country": "", "language": "", "region": ""}


def mixed_plan(city, trade, opts, rng=None):
    rng = rng or random
    trades = [trade] if trade else list(opts["trades"])
    cities = [city] if city else cities_in(opts["cities_from"], opts)
    if not trades:
        raise AutopilotError("Pick at least one trade in the settings for a mixed run.")
    if not cities:
        raise AutopilotError("autopilot.cities in config.yaml has no city for {}.".format(opts["cities_from"]))
    order = rng.sample(trades, len(trades))
    rounds = {name: rng.sample(cities, len(cities)) for name in order}
    return [{"city": rounds[name][number], "trade": name} for number in range(len(cities)) for name in order]


def mixed_label(city, trade, plan):
    cities = len({item["city"]["name"] for item in plan})
    trades = len({item["trade"] for item in plan})
    if city and trade:
        return "{} in {}".format(trade, city["name"])
    if city:
        return "Mixed: {} trades in {}".format(trades, city["name"])
    if trade:
        return "Mixed: {} across {} cities".format(trade, cities)
    return "Mixed: {} trades across {} cities".format(trades, cities)


FOUND_FILE = re.compile(r"^leads_(.+)\.csv$")


def found_origin(file_name, opts):
    match = FOUND_FILE.match(file_name)
    if not match:
        return None, ""
    slug = match.group(1)
    best = None
    for city in opts["cities"]:
        city_slug = lead_store.to_slug(city["name"], "")
        if city_slug and slug.endswith("-" + city_slug) and (best is None or len(city_slug) > len(best[1])):
            best = (city, city_slug)
    if best is None:
        return None, ""
    trade_slug = slug[: -len(best[1]) - 1]
    trade = next((name for name in opts["trades"] if lead_store.to_slug(name, "") == trade_slug), trade_slug.replace("-", " "))
    return dict(best[0]), trade


def found_label(city, trade):
    if city and trade:
        return "Already found: {} in {}".format(trade, city["name"])
    if city:
        return "Already found: every trade in {}".format(city["name"])
    if trade:
        return "Already found: {} in every city".format(trade)
    return "Already found: every trade and city"


def pick_trade(text, opts, rng=None):
    text = (text or "").strip()
    if text:
        return text
    if not opts["trades"]:
        raise AutopilotError("Name a trade, or pick some for the random choice in the settings.")
    return (rng or random).choice(opts["trades"])


def site_language(city, opts):
    chosen = opts["site"]["language"].strip()
    if chosen.lower() != "city":
        return chosen
    return (city or {}).get("language") or ""


def project_folder(name, settings):
    return build_brief.output_dir(settings) / build_brief.folder_name(name)


def _number(value):
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return 0.0


def _known_facts(row):
    return sum(1 for column in ("address", "opening_hours") if (row.get(column) or "").strip())


def weak_website(row, settings):
    if not (row.get("website") or "").strip():
        return True
    score = row.get("website_score")
    if score is None or not str(score).strip():
        return False
    try:
        return float(str(score).strip()) < settings["audit"]["poor_website_below"]
    except ValueError:
        return False


def choose_candidates(rows, opts, settings, root=None, limit=None, skip=()):
    contacted = {row["place_id"] for row in outreach_log.load(root or ROOT)} | set(skip)
    ordered = sorted(
        rows, key=lambda row: (-_number(row.get("score")), -_known_facts(row), (row.get("name") or "").lower())
    )
    chosen = []
    folders = set(skip)
    for row in ordered:
        folder = build_brief.folder_name(row.get("name") or "")
        if (row.get("status") or "").strip() or row["place_id"] in contacted or folder in folders:
            continue
        if (row.get("website") or "").strip() and (opts["only_without_website"] or not weak_website(row, settings)):
            continue
        if opts["require_phone"] and not (row.get("phone") or "").strip():
            continue
        if opts["require_email"] and not (row.get("email") or "").strip():
            continue
        if (project_folder(row.get("name") or "", settings) / "brief.md").exists():
            continue
        chosen.append(row)
        folders.add(folder)
        if len(chosen) >= (limit or opts["sites_per_run"]):
            break
    return chosen


def answers_file(place_id, root=None):
    slug = lead_store.to_slug(place_id, "lead")
    return lead_store.data_dir(root or ROOT) / "autopilot" / "answers" / "{}.json".format(slug)


def stock_folder(name, root=None):
    return (root or ROOT) / "assets" / "stock" / lead_store.to_slug(name, "unnamed")


def _photo_count(folder):
    return len(_read_json(Path(folder) / "sources.json").get("photos", []))


def prepare(place_id, city=None, trade="", settings=None, collect=None, on_event=None):
    settings = settings or lead_search.load_settings()
    opts = options(settings)
    lead, _ = build_brief.find_lead(place_id)
    path = answers_file(lead["place_id"])
    previous = _read_json(path)
    if city is None:
        city = {"name": previous.get("city", ""), "country": previous.get("country", ""), "language": ""}
        city["language"] = previous.get("language", "") if opts["site"]["language"].lower() == "city" else ""

    folder = stock_folder(lead["name"])
    if not (folder / "sources.json").exists():
        try:
            plan = _photo_plan(lead.get("category") or "", trade, lead["name"], settings)
            (collect or find_stock_photos.collect)(plan, folder, settings, on_event)
        except find_stock_photos.StockBusy as error:
            raise PhotosBusy(str(error))
        except find_stock_photos.StockPhotoError as error:
            raise AutopilotError(str(error))

    stack = STACKS[opts["site"]["stack"]]
    answers = {key: opts["site"][key] for key in SITE_FLAGS}
    answers["show_reviews"] = answers["show_reviews"] and bool(str(lead.get("rating") or "").strip())
    answers.update(
        {
            "stack": stack["name"],
            "stack_needs_a_build": stack["needs_a_build"],
            "stack_reason": "Chosen in the autopilot settings.",
        }
    )
    language = site_language(city, opts)
    if language:
        answers["language"] = language
    if opts["site"]["style"].strip():
        answers["style"] = opts["site"]["style"].strip()
    if city.get("name"):
        answers["city"] = city["name"]
    if city.get("country"):
        answers["country"] = city["country"]
    _write_json(path, answers)

    return {
        "place_id": lead["place_id"],
        "name": lead["name"],
        "category": lead.get("category", ""),
        "city": city.get("name", ""),
        "country": city.get("country", ""),
        "language": language,
        "answers_file": str(path),
        "stock_folder": str(folder),
        "stock_photos": _photo_count(folder),
        "project_folder": str(project_folder(lead["name"], settings)),
        "stack_needs_a_build": stack["needs_a_build"],
        "deploy": bool(opts["deploy"]) and deploy_site.has_token(),
        "deploy_name": " ".join(part for part in (lead["name"], city.get("name", "")) if part),
        "sender_name": settings["outreach"]["sender_name"],
        "portfolio_links": settings["outreach"]["portfolio_links"],
        "portfolio_links_per_message": settings["outreach"]["portfolio_links_per_message"],
        "message_rules": settings["outreach"].get("message_rules") or [],
    }


def _photo_plan(category, trade, name, settings):
    plan = find_stock_photos.plan_for_category(category or trade, settings, name)
    if plan["matched"] or not trade:
        return plan
    words = category.replace("_", " ").replace(";", " ").split()
    note = " ".join(words) if len(words) <= settings["stock_photos"]["note_max_words"] else ""
    fallback = find_stock_photos.plan_for_category(trade, settings, name, note)
    return fallback if fallback["matched"] else plan


def drop_photos(place_id, files):
    lead, _ = build_brief.find_lead(place_id)
    folder = stock_folder(lead["name"]).resolve()
    removed = []
    for name in files:
        target = (folder / name).resolve()
        if folder not in target.parents or not target.is_file():
            raise AutopilotError("{} is not a photograph in {}.".format(name, folder))
        target.unlink()
        removed.append(str(target.relative_to(folder)).replace("\\", "/"))
    return removed


def _version_key(path, base):
    parts = path.relative_to(base).parts[0].split(".")
    return tuple(int(part) if part.isdigit() else 0 for part in parts)


def find_builder(opts):
    configured = (opts["builder"]["command"] or "").strip()
    if configured:
        expanded = Path(configured).expanduser()
        if expanded.is_file():
            return str(expanded)
        return shutil.which(configured)

    on_path = shutil.which("claude")
    if on_path:
        return on_path
    home = Path.home()
    for candidate in (home / ".local" / "bin" / "claude", home / ".claude" / "local" / "claude"):
        if candidate.is_file():
            return str(candidate)
    base = home / DESKTOP_COPIES
    copies = sorted(
        base.glob("*/*/claude.app/Contents/MacOS/claude"), key=lambda path: _version_key(path, base), reverse=True
    )
    return str(copies[0]) if copies else None


def builder_environment(root=None):
    environment = dict(os.environ)
    stored = (dotenv_values(Path(root or ROOT) / ".env").get(TOKEN_VARIABLE) or "").strip()
    if stored:
        environment[TOKEN_VARIABLE] = stored
    return environment


def venv_python():
    windows = CODE / "venv" / "Scripts" / "python.exe"
    return "venv/Scripts/python.exe" if windows.exists() else "venv/bin/python"


def _scratch_folder(root=None):
    return lead_store.data_dir(root or ROOT) / "autopilot"


def _command_text():
    text = (CODE / COMMAND_FILE).read_text(encoding="utf-8")
    if text.startswith("---"):
        text = text.split("---", 2)[2]
    return text.strip()


def render_prompt(place_id, settings, root=None):
    header = UNATTENDED.format(
        python=venv_python(),
        output=build_brief.output_dir(settings),
        scratch=_scratch_folder(root),
    )
    body = _command_text().replace("$ARGUMENTS", place_id).replace("$1", place_id)
    return "{}\n{}\n".format(header, body)


def _edit_rule(folder):
    return "Edit(//{}/**)".format(Path(folder).resolve().as_posix().lstrip("/"))


def builder_command(executable, prompt, opts, settings, needs_a_build=False, root=None, resume=""):
    output = build_brief.output_dir(settings)
    allowed = [
        "Read",
        "Glob",
        "Grep",
        "Bash({} scripts/*)".format(venv_python()),
        _edit_rule(output),
        _edit_rule(_scratch_folder(root)),
    ]
    if needs_a_build:
        allowed += ["Bash(npm *)", "Bash(npx *)"]
    command = [executable, "-p", prompt, "--permission-mode", "dontAsk", "--allowedTools"] + allowed
    command += ["--add-dir", str(Path(output).resolve()), "--output-format", "stream-json", "--verbose"]
    if resume:
        command += ["--resume", resume]
    return command + _model_and_effort(opts)


def _model_and_effort(opts):
    extra = []
    model = (opts["builder"]["model"] or "").strip()
    if model:
        extra += ["--model", model]
    effort = (opts["builder"].get("effort") or "").strip()
    if effort:
        extra += ["--effort", effort]
    return extra


def _parse_reply(text):
    text = (text or "").strip()
    try:
        whole = json.loads(text)
    except ValueError:
        whole = None
    if isinstance(whole, dict):
        return whole
    final = None
    for line in text.splitlines():
        if line.startswith(SKIPPED_EVENT):
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and (event.get("type") == "result" or "is_error" in event):
            final = event
    return final or {"is_error": True, "result": text[-500:] or "Claude Code printed nothing."}


def _reply_facts(reply):
    return {
        "models": sorted((reply.get("modelUsage") or {}).keys()),
        "session_id": reply.get("session_id") or "",
        "turns": reply.get("num_turns") or 0,
        "minutes": round((reply.get("duration_ms") or 0) / 60000, 1),
    }


def stream_path(log_path):
    return Path(log_path).with_suffix(".jsonl")


def _step_text(block):
    name = block.get("name", "")
    given = block.get("input") or {}
    if given.get("description"):
        return str(given["description"])
    target = Path(str(given.get("file_path") or given.get("path") or "")).name
    if name in ("Write", "Edit") and target:
        return "Writing {}".format(target)
    if name == "Read" and target:
        return "Reading {}".format(target)
    if name == "Bash":
        return "Running {}".format(str(given.get("command", ""))[:80])
    return name


def activity(log_path):
    found = {"model": "", "now": "", "steps": 0, "limits": None, "session_id": ""}
    path = stream_path(log_path)
    if not path.exists():
        return found
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if line.startswith(SKIPPED_EVENT):
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            kind, subtype = event.get("type"), event.get("subtype")
            if kind == "system" and subtype == "init":
                found["model"] = event.get("model") or found["model"]
                found["session_id"] = event.get("session_id") or found["session_id"]
            elif kind == "system" and subtype == "task_summary" and event.get("detail"):
                found["now"] = str(event["detail"])
            elif kind == "rate_limit_event":
                found["limits"] = event.get("rate_limit_info")
            elif kind == "assistant":
                for block in (event.get("message") or {}).get("content") or []:
                    if isinstance(block, dict) and block.get("type") == "tool_use":
                        found["steps"] += 1
                        found["now"] = _step_text(block)
    return found


PLAN_WINDOWS = [("five_hour", "five-hour"), ("seven_day", "weekly")]


def plan_usage(limits):
    windows = (limits or {}).get("unifiedWindows") or {}
    parts = []
    for key, label in PLAN_WINDOWS:
        window = windows.get(key) or {}
        if window.get("utilization") is None:
            continue
        text = "{}% of the {} limit".format(round(window["utilization"] * 100), label)
        if key == "five_hour" and window.get("resetsAt"):
            text += ", which resets at {}".format(datetime.fromtimestamp(window["resetsAt"]).strftime("%H:%M"))
        parts.append(text)
    return "Claude plan used: {}.".format("; ".join(parts)) if parts else ""


def plan_windows(info):
    info = info or {}
    found = {}
    for key, window in ((info.get("unifiedWindows") or {})).items():
        if key in PLAN_LIMITS and isinstance(window, dict) and window.get("resetsAt"):
            found[key] = {
                "utilization": window.get("utilization") or 0,
                "resetsAt": window["resetsAt"],
                "status": window.get("status") or "",
            }
    kind = info.get("rateLimitType")
    if kind in PLAN_LIMITS and info.get("resetsAt") and kind not in found:
        found[kind] = {"utilization": info.get("utilization") or 0, "resetsAt": info["resetsAt"], "status": ""}
    if kind in found and info.get("status") == "rejected":
        found[kind]["status"] = "rejected"
    return found


def plan_file(root=None):
    return _scratch_folder(root) / "plan_usage.json"


USAGE_LINES = {
    "five_hour": re.compile(r"Current session:\s*(\d+(?:\.\d+)?)%\s*used(?:[^\n]*?resets\s+([^\n]+))?", re.I),
    "seven_day": re.compile(r"Current week \(all models\):\s*(\d+(?:\.\d+)?)%\s*used(?:[^\n]*?resets\s+([^\n]+))?", re.I),
}
RESET_TEXT = re.compile(
    r"(?:([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2}),?\s+(?:at\s+)?)?(\d{1,2})(?::(\d{2}))?\s*([ap]m)\s*(?:\(([^)]+)\))?", re.I
)
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


def _zone(name):
    if not name:
        return None
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo(name.strip())
    except Exception:
        return None


def reset_moment(text, now=None):
    match = RESET_TEXT.search(text or "")
    if not match:
        return 0
    month, day, hour, minute, half, zone = match.groups()
    hour = int(hour) % 12 + (12 if half.lower() == "pm" else 0)
    place = _zone(zone)
    current = datetime.fromtimestamp(now if now is not None else time.time(), place)
    try:
        moment = current.replace(hour=hour, minute=int(minute or 0), second=0, microsecond=0)
        if month:
            if month.lower() not in MONTHS:
                return 0
            moment = moment.replace(month=MONTHS.index(month.lower()) + 1, day=int(day))
            if moment < current - timedelta(days=180):
                moment = moment.replace(year=moment.year + 1)
        elif moment < current:
            moment += timedelta(days=1)
    except ValueError:
        return 0
    return int(moment.timestamp())


def usage_windows(text, now=None):
    found = {}
    for key, pattern in USAGE_LINES.items():
        match = pattern.search(text or "")
        if match:
            found[key] = {
                "utilization": float(match.group(1)) / 100,
                "resetsAt": reset_moment(match.group(2), now) if match.group(2) else 0,
                "status": "",
            }
    return found


PROBE_SYSTEM_PROMPT = "Reply with OK."


def _ask_builder(command, seconds, cwd):
    try:
        finished = subprocess.run(
            command, cwd=str(cwd), capture_output=True, text=True, timeout=seconds, stdin=subprocess.DEVNULL,
            env=builder_environment(),
        )
    except (subprocess.TimeoutExpired, OSError):
        return ""
    return finished.stdout or ""


def probe_command(executable, model):
    return [
        executable, "-p", "OK", "--model", model, "--system-prompt", PROBE_SYSTEM_PROMPT, "--tools", "",
        "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence",
        "--output-format", "stream-json", "--verbose",
    ]


def _streamed_windows(text):
    for line in (text or "").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("type") == "rate_limit_event":
            found = plan_windows(event.get("rate_limit_info"))
            if found:
                return found
    return {}


def read_plan_usage(executable, seconds, probe_model=""):
    if not executable:
        return {}
    shown = _ask_builder([executable, "-p", "/usage", "--no-session-persistence", "--output-format", "json"], seconds, CODE)
    windows = usage_windows(str(_parse_reply(shown).get("result") or ""))
    if windows or not probe_model:
        return windows
    return _streamed_windows(_ask_builder(probe_command(executable, probe_model), seconds, tempfile.gettempdir()))


class PlanGate:
    def __init__(self, opts, root=None, check=None):
        self.lock = threading.Lock()
        self.path = plan_file(root)
        self.windows = _read_json(self.path).get("windows") or {}
        self.limits = {key: opts["builder"][setting] for key, setting in PLAN_LIMITS.items()}
        self.margin = opts["builder"]["resume_margin_seconds"]
        self.every = opts["builder"]["usage_check_seconds"]
        self.check = check
        self.checked = 0.0

    def keep(self, windows):
        if not windows:
            return
        with self.lock:
            self.windows.update(windows)
            _write_json(self.path, {"windows": self.windows, "seen": _now()})

    def note(self, info):
        self.keep(plan_windows(info))

    def refresh(self, force=False):
        if self.check is None:
            return
        with self.lock:
            if not force and time.time() - self.checked < self.every:
                return
            self.checked = time.time()
        self.keep(self.check())

    def blocking(self, now=None):
        now = time.time() if now is None else now
        found = None
        with self.lock:
            for key, limit in self.limits.items():
                window = self.windows.get(key) or {}
                resets = window.get("resetsAt") or 0
                used = (window.get("utilization") or 0) * 100
                if used < limit and window.get("status") != "rejected":
                    continue
                if resets and resets + self.margin <= now:
                    continue
                until = resets + self.margin if resets else now + self.every
                if found is None or until > found["until"]:
                    found = {"window": key, "used": round(used), "limit": limit, "until": until, "known": bool(resets)}
        return found

    def wait_open(self, stop_event, on_pause=None):
        self.refresh()
        while True:
            block = self.blocking()
            if block is None:
                return True
            if on_pause is not None:
                on_pause(block)
            if stop_event.wait(max(1, min(self.every, block["until"] - time.time()))):
                return False
            self.refresh(force=time.time() >= block["until"])


def _clock(stamp):
    moment = datetime.fromtimestamp(stamp)
    if moment.date() == datetime.now().date():
        return moment.strftime("%H:%M")
    return moment.strftime("%a %d %b at %H:%M")


def pause_text(block):
    when = (
        "at {}".format(_clock(block["until"]))
        if block.get("known", True)
        else "once it is below {}% again".format(block["limit"])
    )
    return (
        "Paused at {}% of the {}, so the rest of it stays free for you. Building carries on by itself "
        "{}, from where it stopped.".format(block["used"], PLAN_WINDOW_NAMES[block["window"]], when)
    )


class _StreamReader:
    def __init__(self, path, start=0):
        self.path = Path(path)
        self.offset = start
        self.rest = b""

    def events(self):
        try:
            with open(self.path, "rb") as handle:
                handle.seek(self.offset)
                chunk = handle.read()
                self.offset = handle.tell()
        except OSError:
            return []
        lines = (self.rest + chunk).split(b"\n")
        self.rest = lines.pop()
        found = []
        for line in lines:
            text = line.decode("utf-8", errors="replace").strip()
            if not text or text.startswith(SKIPPED_EVENT):
                continue
            try:
                event = json.loads(text)
            except ValueError:
                continue
            if isinstance(event, dict):
                found.append(event)
        return found


def _note_limits(reader, plan):
    if plan is None:
        return
    for event in reader.events():
        if event.get("type") == "rate_limit_event":
            plan.note(event.get("rate_limit_info"))


def _not_logged_in(reply):
    words = str(reply.get("result") or "").lower()
    signs = ("not logged in", "/login", "invalid api key", "failed to authenticate", "auth login")
    return bool(reply.get("is_error")) and any(sign in words for sign in signs)


def _end(process):
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def run_builder(command, log_path, timeout_seconds, stop_event=None, cwd=None, plan=None, append=False):
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    reply_path = stream_path(log_path)
    started = time.monotonic()
    ending = ""
    mode = "a" if append else "w"
    start = reply_path.stat().st_size if append and reply_path.exists() else 0
    reader = _StreamReader(reply_path, start)

    with open(reply_path, mode, encoding="utf-8") as reply_file, open(log_path, mode, encoding="utf-8") as log:
        try:
            process = subprocess.Popen(
                command, cwd=str(cwd or CODE), stdout=reply_file, stderr=log, stdin=subprocess.DEVNULL,
                env=builder_environment(),
            )
        except OSError as error:
            return {
                "ok": False,
                "result": "Claude Code could not be started: {}".format(error),
                "not_logged_in": False,
                "timed_out": False,
                "stopped": False,
                "paused": False,
            }
        while process.poll() is None:
            _note_limits(reader, plan)
            if plan is not None:
                plan.refresh()
            if stop_event is not None and stop_event.is_set():
                ending = "stopped"
            elif plan is not None and plan.blocking() is not None:
                ending = "paused"
            elif time.monotonic() - started > timeout_seconds:
                ending = "timed_out"
            if ending:
                _end(process)
                break
            time.sleep(POLL_SECONDS)
    _note_limits(reader, plan)

    reply = _parse_reply(_read_from(reply_path, start))
    outcome = {
        "ok": not ending and process.returncode == 0 and not reply.get("is_error"),
        "result": str(reply.get("result") or ""),
        "not_logged_in": _not_logged_in(reply),
        "timed_out": ending == "timed_out",
        "stopped": ending == "stopped",
        "paused": ending == "paused",
    }
    outcome.update(_reply_facts(reply))
    return outcome


def _read_from(path, start):
    with open(path, "rb") as handle:
        handle.seek(start)
        return handle.read().decode("utf-8", errors="replace")


def check_builder(opts, settings=None):
    executable = find_builder(opts)
    if not executable:
        return {
            "state": "missing",
            "path": "",
            "message": "No Claude Code was found on this computer.",
        }
    command = [executable, "-p", CHECK_PROMPT, "--permission-mode", "dontAsk", "--output-format", "json"]
    command += ["--no-session-persistence"] + _model_and_effort(opts)
    seconds = opts["builder"]["check_timeout_seconds"]
    try:
        finished = subprocess.run(
            command, cwd=str(CODE), capture_output=True, text=True, timeout=seconds, stdin=subprocess.DEVNULL,
            env=builder_environment(),
        )
    except subprocess.TimeoutExpired:
        return {"state": "error", "path": executable, "message": "Claude Code did not answer within {} seconds.".format(seconds)}
    except OSError as error:
        return {"state": "error", "path": executable, "message": "Claude Code could not be started: {}".format(error)}

    reply = _parse_reply(finished.stdout)
    if _not_logged_in(reply):
        return {
            "state": "logged_out",
            "path": executable,
            "message": "Claude Code was found but is not logged in.",
        }
    if reply.get("is_error") or finished.returncode:
        detail = str(reply.get("result") or finished.stderr or "no reply").strip()[-300:]
        return {"state": "error", "path": executable, "message": "Claude Code answered with an error: {}".format(detail)}
    models = _reply_facts(reply)["models"]
    answered = " with {}".format(", ".join(models)) if models else ""
    return {
        "state": "ready",
        "path": executable,
        "models": models,
        "message": "Claude Code is logged in and answering{}.".format(answered),
    }


def messages(folder):
    path = Path(folder) / MESSAGES_FILE
    if not path.exists():
        return []
    found = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("## "):
            found.append({"title": line[3:].strip(), "lines": []})
        elif found:
            found[-1]["lines"].append(line)
    return [{"title": item["title"], "text": "\n".join(item["lines"]).strip()} for item in found]


def verify_project(folder):
    folder = Path(folder)
    if not (folder / "brief.md").exists():
        return ["brief.md was never written."]
    _, problems = check_site.check(folder)
    written = {item["title"].lower() for item in messages(folder) if item["text"]}
    missing = [heading for heading in MESSAGE_HEADINGS if heading.lower() not in written]
    if missing:
        problems.append("{} has no {} message.".format(MESSAGES_FILE, " or ".join(missing)))
    return problems


def runs_folder(root=None):
    return _scratch_folder(root) / "runs"


def _now():
    return datetime.now().isoformat(timespec="seconds")


class Run:
    def __init__(self, state, root=None):
        self.state = state
        self.path = runs_folder(root) / "{}.json".format(state["id"])
        self.lock = threading.RLock()
        self.plan = None

    def save(self):
        with self.lock:
            _write_json(self.path, self.state)

    def update(self, **fields):
        with self.lock:
            self.state.update(fields)
            self.save()
            return self.state

    def change(self, candidate, **fields):
        with self.lock:
            candidate.update(fields)
            self.save()

    def add(self, candidate, search):
        with self.lock:
            self.state["candidates"].append(candidate)
            search["picked"] += 1
            self.save()

    def searched(self, search):
        with self.lock:
            self.state["searches"].append(search)
            self.state["found"] += search["found"]
            self.save()

    def snapshot(self):
        with self.lock:
            return json.loads(json.dumps(self.state))


def new_run(city, trade, root=None, plan=None, from_found=False):
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    run_id = stamp
    number = 2
    while (runs_folder(root) / "{}.json".format(run_id)).exists():
        run_id = "{}-{}".format(stamp, number)
        number += 1
    run = Run(
        {
            "id": run_id,
            "started": _now(),
            "finished": "",
            "city": city or {},
            "trade": trade,
            "query": found_label(city, trade) if from_found else mixed_label(city, trade, plan) if plan else "{} {}".format(trade, city["name"]),
            "mixed": bool(plan),
            "from_found": from_found,
            "plan": plan or [],
            "searches": [],
            "state": "searching",
            "message": "",
            "builder": "",
            "builder_problem": "",
            "leads_file": "",
            "found": 0,
            "candidates": [],
        },
        root,
    )
    run.save()
    return run


CONTACT_COLUMNS = ["phone", "email", "instagram", "facebook", "website", "google_maps_link", "contact_search"]


def _candidate(row, city=None, trade=""):
    city = city or {}
    return {
        "place_id": row["place_id"],
        "name": row.get("name", ""),
        "address": row.get("address", ""),
        "city": city.get("name", ""),
        "country_code": city.get("code", ""),
        "trade": trade,
        "place": city,
        **{column: row.get(column, "") for column in CONTACT_COLUMNS},
        "score": row.get("score", ""),
        "state": "waiting",
        "folder": "",
        "photos": 0,
        "problems": [],
        "note": "",
        "summary": "",
        "log": "",
        "command": "/autopilot {}".format(row["place_id"]),
        "sent": [],
    }


def _pause_run(run, block, say):
    message = pause_text(block)
    with run.lock:
        if run.state.get("message") == message:
            return
        if not run.state.get("paused_until"):
            run.state["message_before_pause"] = run.state.get("message", "")
        run.update(message=message, paused_until=datetime.fromtimestamp(block["until"]).isoformat(timespec="seconds"))
    say(message)


def _unpause_run(run):
    with run.lock:
        if run.state.get("paused_until"):
            run.update(message=run.state.pop("message_before_pause", "") or "Building again.", paused_until="")


def _lost_session(outcome):
    return not outcome.get("ok") and "no conversation found" in str(outcome.get("result") or "").lower()


def _build_one(candidate, run, settings, opts, stop_event, build, say=None, resume_from=""):
    say = say or (lambda text: None)
    log = runs_folder() / run.state["id"] / "{}.log".format(lead_store.to_slug(candidate["place_id"], "lead"))
    plan = run.plan or PlanGate(opts)
    build_brief.output_dir(settings).mkdir(parents=True, exist_ok=True)

    prompt = render_prompt(candidate["place_id"], settings)
    needs_a_build = STACKS[opts["site"]["stack"]]["needs_a_build"]
    session, started = resume_from, bool(resume_from)
    while True:
        if not plan.wait_open(stop_event, lambda block: _pause_run(run, block, say)):
            run.change(candidate, state="stopped", session_id=session)
            return
        _unpause_run(run)
        if started:
            run.change(candidate, state="building")
        else:
            run.change(candidate, state="building", log=str(log), started=_now())
        command = builder_command(
            run.state["builder"], RESUME_PROMPT if session else prompt, opts, settings, needs_a_build, resume=session
        )
        outcome = build(command, log, opts["builder"]["timeout_minutes"] * 60, stop_event, plan=plan, append=started)
        started = True
        reached = outcome.get("session_id") or activity(log)["session_id"]
        if outcome.get("paused"):
            session = reached or session
            if not session:
                run.change(candidate, state="paused")
                continue
            run.change(candidate, state="paused", session_id=session)
            say("{}: paused at the plan limit".format(candidate["name"]))
            continue
        if session and _lost_session(outcome):
            session = ""
            continue
        break

    found = activity(log)
    facts = {
        "models": outcome.get("models") or ([found["model"]] if found["model"] else []),
        "session_id": outcome.get("session_id") or found["session_id"],
        "turns": outcome.get("turns") or 0,
        "minutes": outcome.get("minutes") or 0,
        "steps": found["steps"],
        "limits": found["limits"],
        "effort": opts["builder"].get("effort") or "",
        "finished": _now(),
    }
    if outcome["not_logged_in"]:
        run.update(builder_problem="Claude Code is not logged in, so this run stopped building.")
        run.change(candidate, state="paste", **facts)
    elif outcome["stopped"]:
        run.change(candidate, state="stopped", **facts)
    else:
        problems = verify_project(candidate["folder"])
        if outcome["timed_out"]:
            minutes = opts["builder"]["timeout_minutes"]
            problems.insert(0, "Claude Code ran past the {} minute limit and was stopped.".format(minutes))
        elif not outcome["ok"]:
            problems.insert(0, "Claude Code ended with an error: {}".format(outcome["result"][:300]))
        run.change(
            candidate,
            state="attention" if problems else "done",
            problems=problems,
            summary=outcome["result"][:800],
            **facts
        )


def _prepare_once_allowed(candidate, run, settings, opts, stop_event, collect, say):
    seconds, waited = opts["photo_wait_seconds"], 0
    while True:
        try:
            return prepare(candidate["place_id"], candidate["place"], candidate["trade"], settings, collect)
        except PhotosBusy:
            if waited >= opts["photo_wait_max_seconds"]:
                raise AutopilotError(
                    "Pexels still gave no photographs after {} of waiting. Its hourly limit frees up sooner than that, "
                    "so this is probably the monthly one. Continue the run once it resets.".format(_duration(waited))
                )
        note = "Pexels has given out its searches for this hour, so this site tries again every {}.".format(_duration(seconds))
        run.change(candidate, note=note)
        say("{}: {}".format(candidate["name"], note))
        if stop_event.wait(seconds):
            return None
        waited += seconds


def _work_on(candidate, run, settings, opts, stop_event, collect, build, building, say):
    if stop_event.is_set():
        run.change(candidate, state="stopped")
        return
    run.change(candidate, state="photos")
    say("{}: downloading photographs".format(candidate["name"]))
    try:
        prepared = _prepare_once_allowed(candidate, run, settings, opts, stop_event, collect, say)
    except (AutopilotError, build_brief.BriefError) as error:
        run.change(candidate, state="failed", note="", problems=[str(error)])
        say("{}: failed".format(candidate["name"]))
        return
    if prepared is None:
        run.change(candidate, state="stopped", note="")
        say("{}: stopped".format(candidate["name"]))
        return
    run.change(candidate, folder=prepared["project_folder"], photos=prepared["stock_photos"], note="")

    if stop_event.is_set():
        run.change(candidate, state="stopped")
    elif not building or not run.state["builder"] or run.state["builder_problem"]:
        run.change(candidate, state="paste")
    else:
        say("{}: building".format(candidate["name"]))
        _build_one(candidate, run, settings, opts, stop_event, build, say)
    say("{}: {}".format(candidate["name"], candidate["state"]))


def _guarded_work(candidate, run, *arguments):
    try:
        _work_on(candidate, run, *arguments)
    except Exception as error:
        run.change(candidate, state="failed", problems=["Unexpected failure: {}".format(error)])


def _search_or_stop(call, stop_event):
    outcome = {}

    def work():
        try:
            outcome["result"] = call()
        except lead_search.SearchBusy as error:
            outcome["error"] = str(error)
            outcome["busy"] = True
        except lead_search.SearchError as error:
            outcome["error"] = str(error)
        except Exception as error:
            outcome["error"] = "Unexpected failure while searching: {}".format(error)

    worker = threading.Thread(target=work, daemon=True)
    worker.start()
    while worker.is_alive():
        if stop_event.wait(STOP_POLL_SECONDS):
            return None
    return outcome


def _search_until_answered(call, stop_event, opts, on_wait=None):
    attempt = 0
    while True:
        found = _search_or_stop(call, stop_event)
        if found is None or not found.get("busy"):
            return found
        attempt += 1
        seconds = min(opts["busy_wait_max_seconds"], opts["busy_wait_seconds"] * 2 ** (attempt - 1))
        if on_wait is not None:
            on_wait(attempt, seconds)
        if stop_event.wait(seconds):
            return None


def _busy_note(run, say, what):
    def note(attempt, seconds):
        message = (
            "The OpenStreetMap servers are full, so the search for {} tries again in {}, attempt {}. "
            "It keeps trying until they answer, and Stop ends it.".format(what, _duration(seconds), attempt + 1)
        )
        run.update(message=message)
        say(message)

    return note


def _duration(seconds):
    if seconds < 90:
        return "{} seconds".format(int(round(seconds)))
    return "{} minutes".format(int(round(seconds / 60)))


def _keep_awake(opts):
    tool = shutil.which("caffeinate") if opts.get("keep_awake") else None
    if not tool:
        return None
    try:
        return subprocess.Popen(
            [tool, "-i", "-w", str(os.getpid())],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return None


def _finished_sites(settings):
    base = build_brief.output_dir(settings)
    if not base.is_dir():
        return set()
    return {
        lead_store.to_slug(folder.name, "")
        for folder in base.iterdir()
        if folder.is_dir() and (folder / "brief.md").is_file() and check_site.entry_page(folder) and messages(folder)
    }


def tidy_up(settings, root=None, now=None):
    root = Path(root or ROOT)
    opts = options(settings, root)
    removed = {"stock_copies": [], "log_files": 0}
    stock_root = root / "assets" / "stock"
    if opts["delete_stock_copy_when_built"] and stock_root.is_dir():
        finished = _finished_sites(settings)
        for folder in sorted(stock_root.iterdir()):
            if folder.is_dir() and folder.name in finished:
                shutil.rmtree(folder)
                removed["stock_copies"].append(folder.name)
    oldest = (now if now is not None else time.time()) - opts["keep_logs_days"] * 86400
    runs = runs_folder(root)
    if runs.is_dir():
        for folder in sorted(path for path in runs.iterdir() if path.is_dir()):
            for path in folder.iterdir():
                if path.is_file() and path.suffix in (".log", ".jsonl") and path.stat().st_mtime < oldest:
                    path.unlink()
                    removed["log_files"] += 1
            if not any(folder.iterdir()):
                folder.rmdir()
    return removed


def _never_started(candidate):
    return candidate.get("state") == "failed" and not candidate.get("folder")


def unfinished(run):
    return [
        candidate for candidate in run.state.get("candidates", [])
        if candidate.get("state") in UNFINISHED_STATES or _never_started(candidate)
    ]


def _built_by_another_run(candidate, settings):
    folder = project_folder(candidate["name"], settings)
    return not candidate.get("folder") and (folder / "brief.md").is_file()


def _take_from_another_run(candidate, run, settings):
    folder = project_folder(candidate["name"], settings)
    problems = verify_project(folder)
    run.change(
        candidate, state="attention" if problems else "done", folder=str(folder), problems=problems,
        summary="Another run built this site, so it was not built again.",
    )


def _carry_on(candidate, run, settings, opts, stop_event, collect, build, say):
    try:
        session = candidate.get("session_id") or ""
        if session and candidate.get("folder") and Path(candidate["folder"]).is_dir():
            say("{}: carrying on in the same session".format(candidate["name"]))
            _build_one(candidate, run, settings, opts, stop_event, build, say, resume_from=session)
            say("{}: {}".format(candidate["name"], candidate["state"]))
        elif _built_by_another_run(candidate, settings):
            _take_from_another_run(candidate, run, settings)
            say("{}: another run built it already".format(candidate["name"]))
        else:
            _work_on(candidate, run, settings, opts, stop_event, collect, build, True, say)
    except Exception as error:
        run.change(candidate, state="failed", problems=["Unexpected failure: {}".format(error)])


def _execute_continue(run, settings, opts, stop_event, collect, build, say):
    left = unfinished(run)
    run.update(builder=find_builder(opts) or run.state.get("builder", ""))
    if not run.state["builder"]:
        message = "No Claude Code was found, so nothing could carry on. Check it on the Settings page."
        return run.update(state="failed", message=message, finished=_now())
    for candidate in filter(_never_started, left):
        run.change(candidate, state="waiting", problems=[])
    workers = max(1, min(opts["builder"]["parallel"], len(left)))
    run.update(state="building", message="Carrying on with {} unfinished, {} at a time.".format(len(left), workers))
    say(run.state["message"])
    with ThreadPoolExecutor(max_workers=workers) as pool:
        jobs = [pool.submit(_carry_on, candidate, run, settings, opts, stop_event, collect, build, say) for candidate in left]
        for job in jobs:
            job.result()
    for candidate in run.state["candidates"]:
        if candidate["state"] in ("waiting", "photos", "building", "paused"):
            run.change(candidate, state="stopped")
    return run.update(
        state="stopped" if stop_event.is_set() else "done",
        message=_outcome(run.state["candidates"], run.state.get("found") or len(run.state["candidates"])),
        finished=_now(),
    )


def execute(run, settings, stop_event, search=None, collect=None, build=None, building=True, report=None, carry_on=False):
    opts = options(settings)
    if run.plan is None:
        checker = find_builder(opts) if building else ""
        seconds = opts["builder"]["check_timeout_seconds"]
        probe = opts["builder"]["usage_probe_model"]
        run.plan = PlanGate(opts, check=(lambda: read_plan_usage(checker, seconds, probe)) if checker else None)
    awake = _keep_awake(opts)
    try:
        if carry_on:
            return _execute_continue(run, settings, opts, stop_event, collect, build or run_builder, report or (lambda text: None))
        return _execute(
            run, settings, opts, stop_event, search, collect, build or run_builder, building, report or (lambda text: None)
        )
    finally:
        if awake is not None:
            awake.terminate()
        try:
            tidy_up(settings)
        except OSError:
            pass


def _searcher(search, city, trade, opts):
    def call():
        return (search or lead_search.run_search)(
            "{} {}".format(trade, city["name"]),
            limit=opts["search_limit"],
            audit=not opts["only_without_website"],
            place={
                "term": trade,
                "name": city["name"],
                "lookup": city.get("area") or city["name"],
                "country_code": city.get("code", ""),
            },
        )

    return call


def _same(text, wanted):
    return lead_store.to_slug(text or "", "") == lead_store.to_slug(wanted or "", "")


def found_candidates(opts, settings, city=None, trade="", root=None):
    folder = lead_store.data_dir(root or ROOT)
    picked, taken, looked_at = [], set(), 0
    for name in lead_store.list_files(root or ROOT):
        origin, file_trade = found_origin(name, opts)
        if origin is None or (city and not _same(origin["name"], city["name"])) or (trade and not _same(file_trade, trade)):
            continue
        rows = lead_store.load_rows(folder / name)
        looked_at += len(rows)
        for row in choose_candidates(rows, opts, settings, limit=opts["sites_per_search"], skip=taken, root=root):
            taken |= _taken_keys(row)
            picked.append((row, origin, file_trade))
    picked.sort(key=lambda item: (-_number(item[0].get("score")), -_known_facts(item[0]), (item[0].get("name") or "").lower()))
    return picked, looked_at


def _execute_from_found(run, settings, opts, stop_event, collect, build, building, say):
    state = run.state
    found, looked_at = found_candidates(opts, settings, state["city"] or None, state["trade"])
    chosen = found[: opts["sites_per_run"]]
    builder = (find_builder(opts) or "") if building else ""
    run.update(
        builder=builder,
        found=looked_at,
        candidates=[_candidate(row, city, trade) for row, city, trade in chosen],
    )
    if not chosen:
        message = "None of the {} businesses already found fits the settings, or every one that fits is built.".format(looked_at)
        say(message)
        return run.update(state="done", message=message, finished=_now())
    workers = max(1, min(opts["builder"]["parallel"], len(chosen)))
    run.update(
        state="building",
        message="Picked {} of {} that fit, from {} businesses already found, building {} at a time.".format(
            len(chosen), len(found), looked_at, workers
        ),
    )
    say(state["message"])
    with ThreadPoolExecutor(max_workers=workers) as pool:
        jobs = [
            pool.submit(_guarded_work, candidate, run, settings, opts, stop_event, collect, build, building, say)
            for candidate in state["candidates"]
        ]
        for job in jobs:
            job.result()
    for candidate in state["candidates"]:
        if candidate["state"] in ("waiting", "photos", "building", "paused"):
            run.change(candidate, state="stopped")
    return run.update(
        state="stopped" if stop_event.is_set() else "done",
        message=_outcome(state["candidates"], looked_at),
        finished=_now(),
    )


def _execute(run, settings, opts, stop_event, search, collect, build, building, say):
    if run.state.get("from_found"):
        return _execute_from_found(run, settings, opts, stop_event, collect, build, building, say)
    if run.state.get("mixed"):
        return _execute_mixed(run, settings, opts, stop_event, search, collect, build, building, say)
    state = run.state
    city = state["city"]
    run.update(state="searching", message="Searching for {} in {}.".format(state["trade"], city["name"]))
    say(state["message"])

    found = _search_until_answered(
        _searcher(search, city, state["trade"], opts), stop_event, opts,
        _busy_note(run, say, "{} in {}".format(state["trade"], city["name"])),
    )
    if found is None:
        message = (
            "Stopped during the search. A search already sent to the server still finishes on its own, "
            "and its businesses appear on the Leads tab."
        )
        say(message)
        return run.update(state="stopped", message=message, finished=_now())
    if "error" in found:
        say(found["error"])
        return run.update(state="failed", message=found["error"], finished=_now())

    result = found["result"]
    rows = result.get("rows") or []
    chosen = choose_candidates(rows, opts, settings)
    builder = (find_builder(opts) or "") if building else ""
    run.update(
        leads_file=result["path"].name if result.get("path") else "",
        found=len(rows),
        builder=builder,
        candidates=[_candidate(row, city, state["trade"]) for row in chosen],
    )
    if not chosen:
        message = (
            "Found {} businesses for {}, and none of them fits the settings: not contacted yet, not built "
            "before{}{}{}.".format(
                len(rows),
                state["query"],
                ", without a website" if opts["only_without_website"] else ", without a website or with a weak one",
                ", with a phone number" if opts["require_phone"] else "",
                ", with an email" if opts["require_email"] else "",
            )
        )
        say(message)
        return run.update(state="done", message=message, finished=_now())

    workers = max(1, min(opts["builder"]["parallel"], len(chosen)))
    run.update(
        state="building",
        message="Picked {} of {} businesses, building {} at a time.".format(len(chosen), len(rows), workers),
    )
    say(state["message"])
    with ThreadPoolExecutor(max_workers=workers) as pool:
        jobs = [
            pool.submit(_guarded_work, candidate, run, settings, opts, stop_event, collect, build, building, say)
            for candidate in state["candidates"]
        ]
        for job in jobs:
            job.result()

    for candidate in state["candidates"]:
        if candidate["state"] in ("waiting", "photos", "building", "paused"):
            run.change(candidate, state="stopped")
    stopped = stop_event.is_set()
    return run.update(
        state="stopped" if stopped else "done",
        message=_outcome(state["candidates"], len(rows)),
        finished=_now(),
    )


def _taken_keys(row):
    return {row["place_id"], build_brief.folder_name(row.get("name") or "")}


def _execute_mixed(run, settings, opts, stop_event, search, collect, build, building, say):
    state = run.state
    plan = state["plan"]
    wanted = opts["sites_per_run"]
    per_search = max(opts["sites_per_search"], -(-wanted // len(plan)))
    attempts = min(len(plan), wanted * opts["mixed_searches_per_site"])
    workers = max(1, opts["builder"]["parallel"])
    builder = (find_builder(opts) or "") if building else ""
    run.update(state="searching", builder=builder)
    taken, failures, stopped, jobs = set(), 0, False, []

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for number, item in enumerate(plan[:attempts], start=1):
            have = len(state["candidates"])
            if stop_event.is_set() or have >= wanted:
                break
            city, trade = item["city"], item["trade"]
            run.update(message="Search {} of up to {}: {} in {}. Picked {} of {} so far.".format(
                number, attempts, trade, city["name"], have, wanted
            ))
            say(state["message"])
            found = _search_until_answered(
                _searcher(search, city, trade, opts), stop_event, opts,
                _busy_note(run, say, "{} in {}".format(trade, city["name"])),
            )
            if found is None:
                stopped = True
                break
            entry = {"city": city["name"], "country": city.get("country", ""), "trade": trade, "found": 0,
                     "picked": 0, "leads_file": "", "error": found.get("error", "")}
            if entry["error"]:
                run.searched(entry)
                failures += 1
                if failures >= opts["mixed_failures_in_a_row"]:
                    break
                continue
            failures = 0
            result = found["result"]
            rows = result.get("rows") or []
            entry.update(found=len(rows), leads_file=result["path"].name if result.get("path") else "")
            run.searched(entry)
            for row in choose_candidates(rows, opts, settings, limit=min(per_search, wanted - have), skip=taken):
                taken |= _taken_keys(row)
                candidate = _candidate(row, city, trade)
                run.add(candidate, entry)
                jobs.append(pool.submit(_guarded_work, candidate, run, settings, opts, stop_event, collect, build, building, say))
            if jobs:
                run.update(state="building")
        if jobs:
            run.update(message="Searching is over. Picked {} of {}, building {} at a time.".format(
                len(state["candidates"]), wanted, workers
            ))
            say(state["message"])
        for job in jobs:
            job.result()

    for candidate in state["candidates"]:
        if candidate["state"] in ("waiting", "photos", "building", "paused"):
            run.change(candidate, state="stopped")
    stopped = stopped or stop_event.is_set()
    return run.update(state="stopped" if stopped else "done", message=_mixed_outcome(state, failures, opts), finished=_now())


def _mixed_outcome(state, failures, opts):
    searches = state["searches"]
    candidates = state["candidates"]
    if not candidates:
        if failures >= opts["mixed_failures_in_a_row"]:
            return "Stopped searching after {} failed searches in a row: {}".format(failures, searches[-1]["error"])
        return "Searched {} times and found {} businesses, and none of them fits the settings.".format(
            len(searches), state["found"]
        )
    counts = [
        "{} {}".format(sum(1 for item in candidates if item["state"] == name), words)
        for name, words in OUTCOME_WORDS
        if any(item["state"] == name for item in candidates)
    ]
    return "Picked {} businesses from {} searches: {}.".format(len(candidates), len(searches), ", ".join(counts))


OUTCOME_WORDS = [
    ("done", "built"),
    ("attention", "with problems to look at"),
    ("paste", "waiting for the command to be pasted"),
    ("failed", "could not be prepared"),
    ("stopped", "stopped"),
]


def _outcome(candidates, found):
    counts = [
        "{} {}".format(sum(1 for item in candidates if item["state"] == state), words)
        for state, words in OUTCOME_WORDS
        if any(item["state"] == state for item in candidates)
    ]
    return "Picked {} of {} businesses: {}.".format(len(candidates), found, ", ".join(counts))


class Runner:
    def __init__(self):
        self.lock = threading.Lock()
        self.thread = None
        self.stop_event = threading.Event()
        self.run_id = ""
        self.run = None

    def busy(self):
        return self.thread is not None and self.thread.is_alive()

    def start(self, city_text="", random_pick=False, trade_text="", settings=None, mixed=False, from_found=False, **hooks):
        with self.lock:
            if self.busy():
                raise AutopilotError("A run is already going. Stop it, or wait for it to finish.")
            settings = settings or lead_search.load_settings()
            opts = options(settings)
            if from_found:
                city = resolve_city(city_text, opts) if city_text.strip() else None
                run = new_run(city, trade_text.strip(), from_found=True)
            elif mixed:
                city = resolve_city(city_text, opts) if city_text.strip() else None
                trade = trade_text.strip()
                run = new_run(city, trade, plan=mixed_plan(city, trade, opts))
            else:
                city = random_city(opts) if random_pick else resolve_city(city_text, opts)
                run = new_run(city, pick_trade(trade_text, opts))
            self.stop_event = threading.Event()
            self.run_id = run.state["id"]
            self.run = run
            self.thread = threading.Thread(target=self._guarded, args=(run, settings, hooks), daemon=True)
            self.thread.start()
            return run.state

    def carry_on(self, run_id, settings=None, **hooks):
        with self.lock:
            if self.busy():
                raise AutopilotError("A run is already going. Stop it, or wait for it to finish.")
            run = load_run(run_id)
            if run is None:
                raise AutopilotError("That run is not on this computer.")
            if run.state.get("state") not in CONTINUABLE_RUNS or not unfinished(run):
                raise AutopilotError("Nothing in this run is left to finish.")
            settings = settings or lead_search.load_settings()
            run.update(finished="", paused_until="", state="building")
            self.stop_event = threading.Event()
            self.run_id = run.state["id"]
            self.run = run
            hooks["carry_on"] = True
            self.thread = threading.Thread(target=self._guarded, args=(run, settings, hooks), daemon=True)
            self.thread.start()
            return run.state

    def _guarded(self, run, settings, hooks):
        try:
            execute(run, settings, self.stop_event, **hooks)
        except Exception as error:
            run.update(state="failed", message="Unexpected failure: {}".format(error), finished=_now())

    def stop(self):
        if not self.busy():
            return False
        self.stop_event.set()
        return True

    def wait(self, seconds=None):
        if self.thread is not None:
            self.thread.join(seconds)

    def live(self, run_id):
        if self.busy() and self.run_id == run_id:
            return self.run
        return None


def load_run(run_id, runner=None, root=None):
    if not run_id or "/" in run_id or "\\" in run_id or run_id.startswith("."):
        return None
    live = runner.live(run_id) if runner is not None else None
    if live is not None:
        return live
    run = Run({"id": run_id}, root)
    if not run.path.exists():
        return None
    run.state = _read_json(run.path)
    if run.state.get("state") in ACTIVE_STATES:
        for candidate in run.state.get("candidates", []):
            if candidate["state"] in ("waiting", "photos", "building"):
                candidate["state"] = "stopped"
        run.update(state="interrupted", message="The page was closed or restarted while this run was going.")
    return run


def list_runs(runner=None, root=None, limit=20):
    folder = runs_folder(root)
    if not folder.exists():
        return []
    found = []
    for path in sorted(folder.glob("*.json"), reverse=True)[:limit]:
        run = load_run(path.stem, runner, root)
        if run:
            found.append(
                {key: run.state.get(key) for key in ("id", "started", "finished", "query", "state", "message", "found", "mixed")}
                | {"sites": len(run.state.get("candidates", []))}
            )
    return found


def site_url(page, settings):
    base = build_brief.output_dir(settings).resolve()
    relative = Path(page).resolve().relative_to(base).as_posix()
    return "/sites/" + quote(relative)


def _phone_parts(phone):
    return re.split(r"[;,/]", phone or "")[0].strip()


def phone_digits(phone, country_code, settings):
    options = settings["contact_links"]
    first = _phone_parts(phone)
    digits = re.sub(r"\D", "", first)
    if not digits:
        return ""
    if first.startswith("+"):
        return digits
    if first.startswith("00"):
        return digits[2:]
    calling = options["calling_codes"].get(country_code or "")
    if not calling:
        return ""
    if calling == "1" and len(digits) == 11 and digits.startswith("1"):
        return digits
    national = digits if country_code in options["keep_leading_zero"] else digits.lstrip("0")
    return calling + national


def _profile(value, site):
    value = (value or "").strip()
    if not value:
        return "", ""
    if value.lower().startswith(("http://", "https://")) or "{}.com".format(site) in value.lower():
        url = value if value.lower().startswith("http") else "https://" + value
        handle = urlparse(url).path.strip("/").split("/")[0]
        return url, handle
    handle = value.lstrip("@").strip("/")
    return "https://www.{}.com/{}/".format(site, quote(handle)), handle


def email_parts(text):
    lines = (text or "").splitlines()
    if lines and lines[0].lower().startswith("subject:"):
        return lines[0].split(":", 1)[1].strip(), "\n".join(lines[1:]).strip()
    return "", (text or "").strip()


def _web_address(value):
    value = (value or "").strip()
    if not value:
        return ""
    url = value if re.match(r"^[a-z][a-z0-9+.-]*:", value, re.IGNORECASE) else "https://" + value
    parsed = urlparse(url)
    return url if parsed.scheme in ("http", "https") and "." in parsed.netloc else ""


def _search_link(name, city, words):
    query = '"{}" {} {}'.format(name, city, words).replace("  ", " ")
    return "https://www.google.com/search?q=" + quote_plus(query)


def contact_links(candidate, found, settings):
    texts = {item["title"].lower(): item["text"] for item in found}
    links = []
    phone = _phone_parts(candidate.get("phone"))
    digits = phone_digits(phone, candidate.get("country_code"), settings)
    if phone:
        dial = "+" + digits if digits else re.sub(r"[^\d+]", "", phone)
        links.append(("call", "Call {}".format(phone), "tel:" + dial))
    if digits:
        chat = texts.get("viber or whatsapp", "")
        links.append(("message", "WhatsApp", "https://wa.me/{}{}".format(digits, "?text=" + quote(chat, safe="") if chat else "")))
        links.append(("message", "Viber", "viber://chat?number=%2B{}".format(digits)))

    email = re.split(r"[;,]", candidate.get("email") or "")[0].strip()
    if email:
        subject, body = email_parts(texts.get("email", ""))
        query = "subject={}&body={}".format(quote(subject, safe=""), quote(body, safe="")) if subject or body else ""
        links.append(("email", "Email {}".format(email), "mailto:{}{}".format(email, "?" + query if query else "")))

    instagram, handle = _profile(candidate.get("instagram"), "instagram")
    if instagram:
        links.append(("social", "Instagram", instagram))
        if handle:
            links.append(("message", "Instagram DM", "https://ig.me/m/{}".format(quote(handle))))
    facebook, _ = _profile(candidate.get("facebook"), "facebook")
    if facebook:
        links.append(("social", "Facebook", facebook))
    website = _web_address(candidate.get("website"))
    if website:
        links.append(("web", "Website", website))
    if candidate.get("google_maps_link"):
        links.append(("web", "Google Maps", candidate["google_maps_link"]))

    name, city = candidate.get("name", ""), candidate.get("city", "")
    if not email:
        links.append(("search", "Find their email", _search_link(name, city, "email")))
    if not instagram:
        links.append(("search", "Find their Instagram", _search_link(name, city, "instagram")))
    if not facebook:
        links.append(("search", "Find their Facebook", _search_link(name, city, "facebook")))
    if candidate.get("contact_search"):
        links.append(("search", "Owner search", candidate["contact_search"]))
    return [{"kind": kind, "label": label, "href": href} for kind, label, href in links]


def _refresh_contacts(candidate):
    try:
        row, _ = build_brief.find_lead(candidate["place_id"])
    except build_brief.BriefError:
        return
    for column in CONTACT_COLUMNS:
        if (row.get(column) or "").strip():
            candidate[column] = row[column]


def _resume_command(session_id, opts):
    if not session_id:
        return ""
    on_path = shutil.which("claude") or (Path.home() / ".local" / "bin" / "claude").is_file()
    program = "claude" if on_path else '"{}"'.format(find_builder(opts) or "claude")
    return 'cd "{}" && {} --resume {}'.format(CODE, program, session_id)


def view(run, settings=None):
    settings = settings or lead_search.load_settings()
    opts = options(settings)
    state = run.snapshot()
    latest = (None, "")
    sent_log = outreach_log.load(ROOT)
    for candidate in state.get("candidates", []):
        folder = Path(candidate["folder"]) if candidate["folder"] else None
        found = messages(folder) if folder else []
        page = check_site.entry_page(folder) if folder else None
        candidate["messages"] = found
        candidate["site_url"] = site_url(page, settings) if page else ""
        published = deploy_site.read_record(folder) if folder else {}
        candidate["live_url"] = published.get("url", "")
        candidate["live_public"] = bool(published.get("public"))
        if candidate["state"] in ("paste", "stopped") and found and page:
            candidate["problems"] = verify_project(folder)
            candidate["state"] = "attention" if candidate["problems"] else "done"
        if candidate["state"] == "building" and candidate.get("log"):
            candidate["activity"] = activity(candidate["log"])
            if candidate["activity"]["limits"]:
                latest = (candidate["activity"]["limits"], "9999")
        elif candidate.get("limits") and candidate.get("finished", "") > latest[1]:
            latest = (candidate["limits"], candidate["finished"])
        _refresh_contacts(candidate)
        candidate["contacts"] = contact_links(candidate, found, settings)
        candidate["resume"] = _resume_command(candidate.get("session_id"), opts)
        logged = [
            {"channel": item["channel"], "on": item["sent_at"]}
            for item in sent_log
            if item["place_id"] == candidate["place_id"] and item.get("sent_at")
        ]
        candidate["sent"] = logged or candidate.get("sent", [])
    state["plan_usage"] = plan_usage(latest[0] or {"unifiedWindows": _current_windows()})
    return state


def _current_windows():
    now = time.time()
    kept = _read_json(plan_file()).get("windows") or {}
    return {key: window for key, window in kept.items() if (window.get("resetsAt") or 0) > now}


def mark_sent(run, place_id, channel, settings=None):
    settings = settings or lead_search.load_settings()
    candidate = next((item for item in run.state.get("candidates", []) if item["place_id"] == place_id), None)
    if candidate is None:
        raise AutopilotError("That business is not part of this run.")
    try:
        row = outreach_log.record_send(ROOT, place_id, candidate["name"], channel, settings)
    except outreach_log.OutreachError as error:
        raise AutopilotError(str(error))
    run.change(candidate, sent=candidate.get("sent", []) + [{"channel": channel, "on": row["sent_at"]}])
    return row


def _print_json(payload):
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="Runs a city start to finish with the saved autopilot settings.")
    commands = parser.add_subparsers(dest="action", required=True)

    commands.add_parser("settings", help="Print the autopilot settings in force")

    prepare_command = commands.add_parser("prepare", help="Download the stock photographs and write the answers")
    prepare_command.add_argument("place_id", help="The place_id, or the business name")
    prepare_command.add_argument("--city", help="The city the lead is in, when the answers do not say yet")
    prepare_command.add_argument("--trade", default="", help="Trade to search photographs for when the lead has none")

    drop_command = commands.add_parser("drop-photo", help="Remove stock photographs that do not belong")
    drop_command.add_argument("place_id", help="The place_id, or the business name")
    drop_command.add_argument("files", nargs="+", help="Paths as sources.json writes them, such as hero/hero_1.jpg")

    run_command = commands.add_parser("run", help="Search a city and build the best candidates")
    where = run_command.add_mutually_exclusive_group(required=True)
    where.add_argument("--city", help="The city to search")
    where.add_argument("--random", action="store_true", help="Pick a random city from autopilot.cities")
    where.add_argument(
        "--found", action="store_true",
        help="Build from the businesses earlier searches found, best first, with no new search",
    )
    where.add_argument(
        "--mixed", action="store_true",
        help="Search one trade and city after another, from the settings, until the run has its sites",
    )
    run_command.add_argument("--in", dest="mixed_city", default="", help="With --mixed, keep to this one city")
    run_command.add_argument("--trade", default="", help="The trade, or a random one from the settings")
    run_command.add_argument(
        "--no-build", action="store_true", help="Stop after the photographs and print the command for each lead"
    )

    commands.add_parser("check-builder", help="Ask Claude Code for one word to see whether it can build")
    continue_command = commands.add_parser("continue", help="Carry on with the unfinished sites of a run that stopped")
    continue_command.add_argument("run_id", help="The run, such as 20261217-230505")
    commands.add_parser("plan-usage", help="Print how much of the Claude plan is used, the way /usage shows it")
    commands.add_parser("tidy", help="Delete the stock copies of finished sites and logs older than keep_logs_days")
    arguments = parser.parse_args()

    try:
        settings = lead_search.load_settings()
        opts = options(settings)
        if arguments.action == "settings":
            _print_json({key: value for key, value in opts.items() if key != "cities"})
        elif arguments.action == "prepare":
            city = resolve_city(arguments.city, opts) if arguments.city else None
            _print_json(prepare(arguments.place_id, city, arguments.trade, settings))
        elif arguments.action == "drop-photo":
            _print_json({"removed": drop_photos(arguments.place_id, arguments.files)})
        elif arguments.action == "check-builder":
            _print_json(check_builder(opts, settings))
        elif arguments.action == "continue":
            runner = Runner()
            runner.carry_on(arguments.run_id, settings, report=lambda text: print("  " + text))
            runner.wait()
            run = load_run(arguments.run_id)
            print("\n{}\n".format(run.state["message"]))
        elif arguments.action == "tidy":
            _print_json(tidy_up(settings))
        elif arguments.action == "plan-usage":
            windows = read_plan_usage(
                find_builder(opts), opts["builder"]["check_timeout_seconds"], opts["builder"]["usage_probe_model"]
            )
            _print_json({"windows": windows, "text": plan_usage({"unifiedWindows": windows}) or "Claude Code did not say."})
        else:
            if arguments.found:
                city = resolve_city(arguments.mixed_city, opts) if arguments.mixed_city else None
                run = new_run(city, arguments.trade.strip(), from_found=True)
                print("\n{}\n".format(run.state["query"]))
            elif arguments.mixed:
                city = resolve_city(arguments.mixed_city, opts) if arguments.mixed_city else None
                run = new_run(city, arguments.trade.strip(), plan=mixed_plan(city, arguments.trade.strip(), opts))
                print("\n{}\n".format(run.state["query"]))
            else:
                city = random_city(opts) if arguments.random else resolve_city(arguments.city, opts)
                run = new_run(city, pick_trade(arguments.trade, opts))
                print("\n{} ({})\n".format(run.state["query"], city.get("country") or "country not in the list"))
            execute(run, settings, threading.Event(), building=not arguments.no_build, report=lambda text: print("  " + text))
            for candidate in run.state["candidates"]:
                print("\n{}: {}".format(candidate["name"], candidate["state"]))
                if candidate["folder"]:
                    print("  folder: {}".format(candidate["folder"]))
                if candidate["state"] == "paste":
                    print("  paste into Claude Code: {}".format(candidate["command"]))
                for problem in candidate["problems"]:
                    print("  - {}".format(problem))
            print()
    except (AutopilotError, build_brief.BriefError, lead_search.SearchError) as error:
        print("\nERROR: {}\n".format(error))
        raise SystemExit(1)


if __name__ == "__main__":
    main()

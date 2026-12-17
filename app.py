import sys
from pathlib import Path

from flask import Flask, abort, jsonify, render_template, request, send_file

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "scripts"))

import autopilot
import build_brief
import dashboard
import lead_search
import lead_store
import local_settings
import mail_account
import outreach_log

app = Flask(__name__)
RUNNER = autopilot.Runner()


def _safe_file(name):
    if not name:
        return None
    candidate = (lead_store.data_dir(ROOT) / name).resolve()
    if candidate.parent != lead_store.data_dir(ROOT).resolve():
        return None
    if not candidate.name.startswith("leads_") or candidate.suffix != ".csv":
        return None
    if not candidate.exists():
        return None
    return candidate


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/api/usage")
def usage():
    settings = lead_search.load_settings()
    summary = lead_search.usage_summary(settings)
    summary["has_google_key"] = bool(lead_search.google_key())
    summary["has_builder"] = bool(autopilot.find_builder(autopilot.options(settings)))
    summary["has_deploy_token"] = autopilot.deploy_site.has_token()
    summary["mailbox"] = mail_account.status(settings)
    return jsonify(summary)


@app.get("/api/overview")
def overview():
    return jsonify(dashboard.overview(dashboard.gather(runner=RUNNER), RUNNER))


@app.get("/api/history")
def history():
    return jsonify({"events": dashboard.history(dashboard.gather(runner=RUNNER))})


@app.get("/api/sites")
def sites():
    settings = lead_search.load_settings()
    return jsonify({
        "sites": dashboard.gather(settings, RUNNER)["sites"],
        "channels": settings["outreach"]["channels"],
    })


@app.post("/api/sites/sent")
def site_sent():
    payload = request.get_json(silent=True) or {}
    try:
        row = dashboard.record_send(payload.get("place_id") or "", payload.get("channel") or "")
    except outreach_log.OutreachError as error:
        return jsonify({"error": str(error)}), 400
    return jsonify({"sent_at": row["sent_at"], "follow_up_due": row["follow_up_due"]})


@app.post("/api/sites/email")
def site_email():
    payload = request.get_json(silent=True) or {}
    try:
        address = dashboard.save_email(payload.get("place_id") or "", payload.get("email") or "")
    except dashboard.LeadError as error:
        return jsonify({"error": str(error)}), 400
    except lead_store.FileLocked as error:
        return jsonify({"error": str(error)}), 409
    return jsonify({"email": address})


@app.post("/api/sites/discard")
def site_discard():
    payload = request.get_json(silent=True) or {}
    folder = payload.get("folder") or ""
    live = RUNNER.run if RUNNER.busy() else None
    if live is not None and any(item.get("folder") == folder for item in live.snapshot().get("candidates", [])):
        return jsonify({"error": "That site belongs to the run going now. Stop it first, or wait for it to finish."}), 409
    try:
        result = dashboard.discard_site(folder)
    except dashboard.LeadError as error:
        return jsonify({"error": str(error)}), 400
    except dashboard.deploy_site.DeployError as error:
        return jsonify({"error": "Nothing was deleted, because Cloudflare did not take the address down: {}".format(error)}), 502
    except lead_store.FileLocked as error:
        return jsonify({"error": str(error)}), 409
    return jsonify(result)


@app.post("/api/sites/response")
def site_response():
    payload = request.get_json(silent=True) or {}
    try:
        dashboard.record_response(payload.get("place_id") or "", payload.get("response") or "")
    except outreach_log.OutreachError as error:
        return jsonify({"error": str(error)}), 400
    return jsonify({"response": payload["response"]})


@app.post("/api/sites/own-project")
def site_own_project():
    payload = request.get_json(silent=True) or {}
    try:
        record = dashboard.move_to_own_project(payload.get("folder") or "")
    except dashboard.deploy_site.DeployError as error:
        return jsonify({"error": str(error)}), 400
    return jsonify({"project": record["project"], "url": record["url"], "public": record["public"]})


@app.get("/api/settings")
def page_settings():
    settings = lead_search.load_settings()
    return jsonify(
        {
            "default_limit": settings["search"]["default_limit"],
            "poor_website_below": settings["audit"]["poor_website_below"],
        }
    )


@app.get("/api/files")
def files():
    return jsonify({"files": lead_store.list_files(ROOT)})


@app.get("/api/leads")
def leads():
    path = _safe_file(request.args.get("file"))
    if not path:
        return jsonify({"error": "Unknown file."}), 404
    return jsonify({"file": path.name, "rows": lead_store.load_rows(path)})


@app.post("/api/search")
def search():
    payload = request.get_json(silent=True) or {}
    query = (payload.get("query") or "").strip()
    limit = payload.get("limit")

    if not query:
        return jsonify({"error": "Enter a search first."}), 400

    if limit in (None, ""):
        limit = None
    else:
        try:
            limit = int(limit)
        except (TypeError, ValueError):
            return jsonify({"error": "The limit has to be a whole number."}), 400
        if limit < 1:
            return jsonify({"error": "The limit has to be at least 1."}), 400

    try:
        result = lead_search.run_search(query, limit=limit)
    except lead_search.SearchError as error:
        return jsonify({"error": str(error)}), 400
    except Exception as error:
        return jsonify({"error": "Unexpected failure: {}".format(error)}), 500

    if not result["leads"]:
        return jsonify({"error": "No results. Try a different term or place."}), 404

    return jsonify(
        {
            "file": result["path"].name,
            "source": result["source"],
            "found": len(result["leads"]),
            "without_website": result["without_website"],
            "merged_with": result.get("previous"),
            "calls": result.get("calls", 0),
        }
    )


@app.post("/api/status")
def status():
    payload = request.get_json(silent=True) or {}
    path = _safe_file(payload.get("file"))
    place_id = payload.get("place_id")
    new_status = payload.get("status", "")

    if not path or not place_id:
        return jsonify({"error": "Unknown file or business."}), 404
    if new_status not in lead_store.STATUSES:
        return jsonify({"error": "Unknown status."}), 400

    try:
        saved = lead_store.update_status(path, place_id, new_status)
    except lead_store.FileLocked as error:
        return jsonify({"error": str(error)}), 409

    if not saved:
        return jsonify({"error": "Business not found in this file."}), 404

    return jsonify({"saved": True})


@app.get("/api/export")
def export():
    path = _safe_file(request.args.get("file"))
    if not path:
        return jsonify({"error": "Unknown file."}), 404
    return send_file(path, as_attachment=True, download_name=path.name)


def _trade_words(categories):
    chosen = {}
    for name in categories:
        key = lead_store.to_slug(name, "")
        if key not in chosen or chosen[key].isascii():
            chosen[key] = name
    return sorted(chosen.values())


def _autopilot_page_data():
    settings = lead_search.load_settings()
    opts = autopilot.options(settings)
    return {
        "settings": {key: value for key, value in opts.items() if key != "cities"},
        "cities": opts["cities"],
        "regions": list(autopilot.REGIONS.items()),
        "stacks": [[key, stack["name"]] for key, stack in autopilot.STACKS.items()],
        "efforts": list(autopilot.EFFORTS.items()),
        "has_deploy_token": autopilot.deploy_site.has_token(),
        "trades": _trade_words(settings["osm_categories"]),
        "builder": autopilot.find_builder(opts) or "",
        "sender_name": settings["outreach"]["sender_name"],
        "portfolio_links": len(settings["outreach"]["portfolio_links"] or []),
        "channels": settings["outreach"]["channels"],
        "default_language": settings["brief"]["default_language"],
        "personal": local_settings.view(settings),
        "mailbox_providers": mail_account.provider_names(settings),
        "mailbox": mail_account.status(settings),
        "running": RUNNER.run_id if RUNNER.busy() else "",
    }


@app.get("/api/autopilot")
def autopilot_page():
    return jsonify(_autopilot_page_data())


@app.post("/api/autopilot/settings")
def autopilot_settings():
    payload = request.get_json(silent=True) or {}
    try:
        personal = None
        if "personal" in payload:
            current = lead_search.load_settings()
            personal = local_settings.clean(payload["personal"], local_settings.view(current), current["mailbox"]["providers"])
        autopilot.save({key: value for key, value in payload.items() if key != "personal"})
        if personal is not None:
            local_settings.write(personal)
    except (autopilot.AutopilotError, local_settings.LocalSettingsError) as error:
        return jsonify({"error": str(error)}), 400
    return jsonify(_autopilot_page_data())


def _mailbox_failure(error):
    return jsonify({"error": str(error)}), 400


@app.get("/api/mailbox")
def mailbox_status():
    return jsonify(mail_account.status(lead_search.load_settings()))


@app.post("/api/mailbox/check")
def mailbox_check():
    try:
        return jsonify(mail_account.check(lead_search.load_settings()))
    except mail_account.MailboxError as error:
        return _mailbox_failure(error)


@app.get("/api/mailbox/messages")
def mailbox_messages():
    folder = request.args.get("folder", "inbox")
    if folder not in mail_account.FOLDERS:
        return jsonify({"error": "The folder is inbox or sent."}), 400
    try:
        return jsonify(mail_account.list_messages(lead_search.load_settings(), folder))
    except mail_account.MailboxError as error:
        return _mailbox_failure(error)


@app.get("/api/mailbox/messages/<folder>/<int:uid>")
def mailbox_message(folder, uid):
    if folder not in mail_account.FOLDERS:
        return jsonify({"error": "The folder is inbox or sent."}), 400
    try:
        return jsonify(mail_account.read_message(lead_search.load_settings(), folder, uid))
    except mail_account.MailboxError as error:
        return _mailbox_failure(error)


@app.post("/api/mailbox/send")
def mailbox_send():
    payload = request.get_json(silent=True) or {}
    reply = payload.get("reply") if isinstance(payload.get("reply"), dict) else None
    try:
        sent = mail_account.send(
            lead_search.load_settings(),
            str(payload.get("to") or ""),
            str(payload.get("subject") or ""),
            str(payload.get("body") or ""),
            place_id=str(payload.get("place_id") or ""),
            name=str(payload.get("name") or ""),
            reply=reply,
        )
    except (mail_account.MailboxError, outreach_log.OutreachError) as error:
        return _mailbox_failure(error)
    return jsonify(sent)


@app.post("/api/autopilot/check")
def autopilot_check():
    opts = autopilot.options()
    return jsonify(autopilot.check_builder(opts))


@app.post("/api/autopilot/start")
def autopilot_start():
    payload = request.get_json(silent=True) or {}
    try:
        state = RUNNER.start(
            city_text=payload.get("city") or "",
            random_pick=bool(payload.get("random")),
            trade_text=payload.get("trade") or "",
            mixed=bool(payload.get("mixed")),
            from_found=bool(payload.get("from_found")),
        )
    except autopilot.AutopilotError as error:
        return jsonify({"error": str(error)}), 409 if RUNNER.busy() else 400
    return jsonify({"id": state["id"]})


@app.post("/api/autopilot/runs/<run_id>/continue")
def autopilot_continue(run_id):
    try:
        state = RUNNER.carry_on(run_id)
    except autopilot.AutopilotError as error:
        return jsonify({"error": str(error)}), 409 if RUNNER.busy() else 400
    return jsonify({"id": state["id"]})


@app.post("/api/autopilot/stop")
def autopilot_stop():
    return jsonify({"stopping": RUNNER.stop()})


@app.get("/api/autopilot/runs")
def autopilot_runs():
    return jsonify({"runs": autopilot.list_runs(RUNNER), "running": RUNNER.run_id if RUNNER.busy() else ""})


@app.get("/api/autopilot/runs/<run_id>")
def autopilot_run(run_id):
    run = autopilot.load_run(run_id, RUNNER)
    if not run:
        return jsonify({"error": "Unknown run."}), 404
    return jsonify(autopilot.view(run))


@app.post("/api/autopilot/runs/<run_id>/sent")
def autopilot_sent(run_id):
    run = autopilot.load_run(run_id, RUNNER)
    if not run:
        return jsonify({"error": "Unknown run."}), 404
    payload = request.get_json(silent=True) or {}
    try:
        row = autopilot.mark_sent(run, payload.get("place_id") or "", payload.get("channel") or "")
    except autopilot.AutopilotError as error:
        return jsonify({"error": str(error)}), 400
    return jsonify({"sent_at": row["sent_at"], "follow_up_due": row["follow_up_due"]})


@app.get("/sites/<path:relative>")
def built_site(relative):
    base = build_brief.output_dir(lead_search.load_settings()).resolve()
    target = (base / relative).resolve()
    if base not in target.parents or not target.is_file():
        abort(404)
    project = base / target.relative_to(base).parts[0]
    if not (project / "brief.md").is_file():
        abort(404)
    return send_file(target)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)

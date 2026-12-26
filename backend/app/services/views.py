"""Turns database rows into the answers in docs/API.md ("Sample answers"). No secrets, one organizer at a time. Owner: FS1"""
from datetime import date, datetime, timezone

from app.models.proposal import ProposalRead
from app.services import scoring, supabase

STATUSES = ["submitted", "info", "offered", "in_discussion", "expired", "approved", "declined", "closed"]
HISTORY = {"submitted": "Request submitted", "approved": "Approved", "offer_sent": "Offer sent",
           "offer_sent_again": "Offer sent again", "info_asked": "Asked for information", "staff_declined": "Declined",
           "offer_accepted": "They accepted the offer", "offer_countered": "They sent a counter offer",
           "offer_declined": "They declined the offer", "info_answered": "They answered our question",
           "still_interested": "They are still interested", "offer_ended": "Offer ended", "closed": "Closed"}
SORTS = {"newest": None, "date": lambda i: i["date"], "score": lambda i: -(i["score"] or 0), "amount": lambda i: -i["asked"]}


def money(x):
    return None if x is None else int(x) if float(x) == int(x) else float(x)


def _note(status: str, status_at: str) -> str:
    days = max((datetime.now(timezone.utc) - datetime.fromisoformat(status_at)).days, 0)
    ago = "today" if days == 0 else f"{days} day{'s' if days > 1 else ''}"
    return {"submitted": f"Waiting {ago} for review", "info": f"Waiting for their answer, {ago}",
            "offered": "Offer sent, waiting for their answer", "in_discussion": f"They replied, waiting {ago}",
            "expired": "The offer ended", "approved": "Approved", "declined": "Declined", "closed": "Closed"}[status]


def request_list(status: str | None, q: str, sort: str) -> dict:
    rows = supabase.all_requests()
    counts = {s: sum(r["status"] == s for r in rows) for s in STATUSES}
    organizers = {o["id"]: o for o in supabase.rows_in("organizers", "id,org_name", "id", list({r["organizer_id"] for r in rows}))}
    packaged = {p["request_id"] for p in supabase.rows_in("request_packages", "request_id", "request_id", [r["id"] for r in rows])}
    low = supabase.newest_rules()["low_score_below"]
    items = [{
        "id": r["id"], "code": r["code"], "name": r["name"],
        "organizer": (organizers.get(r["organizer_id"]) or {}).get("org_name") or r["org_name"],
        "date": r["event_date"], "people": r["people"], "asked": money(r["support_amount"]),
        "hasPackages": r["id"] in packaged, "status": r["status"], "score": r["score"],
        "note": _note(r["status"], r["status_at"]),
        "missesRule": any(not c["ok"] for c in r["rule_checks"] or []),
    } for r in rows if not status or r["status"] == status]
    if q:
        items = [i for i in items if q.lower() in f"{i['name']} {i['organizer']} {i['code']}".lower()]
    if SORTS.get(sort):
        items.sort(key=SORTS[sort])
    items.sort(key=lambda i: i["score"] is not None and i["score"] < low)  # low scores last
    return {"counts": counts, "items": items}


def request_detail(request_id: str) -> dict | None:
    r = supabase.get_request(request_id)
    if not r:
        return None
    one = [request_id]
    packages = supabase.rows_in("request_packages", "id,position,name,amount,includes", "request_id", one)
    offers = sorted(supabase.rows_in("offers", "*", "request_id", one), key=lambda o: o["created_at"])
    events = sorted(supabase.rows_in("request_events", "*", "request_id", one), key=lambda e: e["id"])
    messages = sorted(supabase.rows_in("messages", "id,kind,body,needs_reply", "request_id", one), key=lambda m: m["id"])
    staff_ids = list({e["staff_id"] for e in events if e["staff_id"]})
    names = {s["user_id"]: s["display_name"] for s in supabase.rows_in("staff", "user_id,display_name", "user_id", staff_ids)}
    organizer = supabase.rows_in("organizers", "id,contact_name,org_name,phone", "id", [r["organizer_id"]])
    who = organizer[0] if organizer else {}
    result = (supabase.get_file(r["file_id"]) or {}).get("ai_result")
    read = ProposalRead.model_validate(result) if result else None
    rules = supabase.rules_version(r["rules_version"]) if r["rules_version"] else None
    offer = offers[-1] if offers else None
    said = next((m for m in reversed(messages) if m["needs_reply"] and m["kind"] in ("typed_offer", "counter_offer")), None)
    approval = next((e for e in reversed(events) if e["kind"] in ("approved", "offer_accepted")), None)
    agreed = None
    if r["status"] == "approved":
        agreed = {"amount": money(r["agreed_amount"]), "includes": r["agreed_includes"], "at": r["approved_at"],
                  "by": names.get(approval["staff_id"]) if approval else None}
    advice = r["advice"]
    return {
        "id": r["id"], "code": r["code"], "status": r["status"], "name": r["name"], "type": r["event_type"],
        "city": r["city"], "venue": r["venue"], "date": r["event_date"], "people": r["people"],
        "asked": money(r["support_amount"]), "note": r["support_note"],
        "packages": [{"id": p["id"], "name": p["name"], "amount": money(p["amount"]), "includes": p["includes"]}
                     for p in sorted(packages, key=lambda p: p["position"])],
        "rival_app": read.rival_app if read else None,
        "score": r["score"], "score_parts": r["score_parts"],
        "score_notes": scoring.score_notes(read.score_facts) if read else None,
        "weights": {k: rules[k] for k in ("audience_fit", "mobility_demand", "measurable_value", "brand_visibility")} if rules else None,
        "rule_checks": r["rule_checks"],
        "advice": {k: advice[k] for k in ("suggestion", "sure", "reasons")} if advice else None,
        "offer": {"id": offer["id"], "amount": money(offer["amount"]), "includes": offer["includes"], "status": offer["status"],
                  "ends_at": offer["ends_at"], "counter_amount": money(offer["counter_amount"]),
                  "counter_includes": offer["counter_includes"]} if offer else None,
        "organizer_said": {"kind": said["kind"], "text": said["body"]} if said else None,
        "organizer": {"id": r["organizer_id"], "name": who.get("contact_name") or r["contact_name"],
                      "org": who.get("org_name") or r["org_name"], "phone": who.get("phone") or r["phone"]},
        "agreed": agreed,
        "budget_left": money(supabase.budget_left()),
        "history": [{"at": e["created_at"], "text": HISTORY[e["kind"]], "by": names.get(e["staff_id"])} for e in events],
    }

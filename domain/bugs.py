"""Фейкові баги релізу — з пріоритетом P0-P4 (потрібен для перевірки
готовності релізу: чи є відкриті P0/P1 багі)."""

BUGS = {
    "BUG-3001": {
        "release": "R50", "title": "Payment gateway timeout under load",
        "priority": "P0", "status": "open",
        "root_cause": "Connection pool exhaustion", "found_by": "AQA",
    },
    "BUG-3002": {
        "release": "R50", "title": "Wrong currency symbol on invoice PDF",
        "priority": "P3", "status": "open",
        "root_cause": "Locale config missing", "found_by": "QA",
    },
    "BUG-3003": {
        "release": "R50", "title": "Permission check bypassed for guest role",
        "priority": "P0", "status": "open",
        "root_cause": "Missing auth middleware on new endpoint", "found_by": "QA",
    },
    "BUG-3004": {
        "release": "R50", "title": "Slow load on reports page",
        "priority": "P4", "status": "open",
        "root_cause": "Unoptimized query", "found_by": "Client",
    },
    "BUG-2001": {
        "release": "R49", "title": "Duplicate email notifications",
        "priority": "P2", "status": "fixed",
        "root_cause": "Retry logic without idempotency key", "found_by": "QA",
    },
    "BUG-2002": {
        "release": "R49", "title": "Minor UI misalignment on mobile",
        "priority": "P4", "status": "fixed",
        "root_cause": "CSS flexbox regression", "found_by": "QA",
    },
}


def list_release_bugs(release: str) -> dict:
    ids = [bid for bid, b in BUGS.items() if b["release"] == release.strip().upper()]
    if not ids:
        return {"error": "not_found", "release": release}
    return {"release": release, "bug_ids": ids, "count": len(ids)}


def get_bug_details(bug_id: str) -> dict:
    b = BUGS.get(bug_id.strip().upper())
    if not b:
        return {"error": "not_found", "bug_id": bug_id}
    return b


def open_high_priority_count(release: str) -> int:
    """Детермінована перевірка (не LLM) — скільки відкритих P0/P1 багів
    у релізі. Це джерело правди для критика й для guardrail-хука."""
    release = release.strip().upper()
    return sum(
        1 for b in BUGS.values()
        if b["release"] == release and b["status"] == "open"
        and b["priority"] in ("P0", "P1")
    )

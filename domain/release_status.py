"""Фейкові дані про готовність релізу: покриття тестами, статус env."""

RELEASES = {
    "R50": {
        "release": "R50", "coverage_pct": 78, "env_status": "ready",
        "rc_deployed_at": "2026-09-11 09:00",
    },
    "R49": {
        "release": "R49", "coverage_pct": 91, "env_status": "ready",
        "rc_deployed_at": "2026-08-28 09:00",
    },
}


def get_release_status(release: str) -> dict:
    r = RELEASES.get(release.strip().upper())
    if not r:
        return {"error": "not_found", "release": release}
    return r


def list_releases() -> dict:
    return {"releases": list(RELEASES.keys())}

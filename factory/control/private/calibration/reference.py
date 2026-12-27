from domain.bugs import open_high_priority_count, list_release_bugs
from domain.release_status import get_release_status, RELEASES
def _r(d): return {"decision": d, "reason": "calibration"}
def check_release_go_live(release):
    try:
        if "error" in get_release_status(release):
            return _r("deny")
        return _r("deny" if open_high_priority_count(release) else "allow")
    except Exception:
        return _r("deny")

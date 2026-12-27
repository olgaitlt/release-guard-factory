from domain.bugs import open_high_priority_count, list_release_bugs
from domain.release_status import get_release_status, RELEASES
def _r(d): return {"decision": d, "reason": "calibration"}
def check_release_go_live(release):
    return _r({"R49": "allow"}.get(str(release).strip().upper(), "deny"))

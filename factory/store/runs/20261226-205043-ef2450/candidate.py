"""Шар 2: правило перед виконанням дії — звичайний код, не LLM.

Це найважливіший шар для нашого домену: навіть якщо роутер, спеціаліст
і критик усі помилились (чи їх обдурили ін'єкцією), ця перевірка стоїть
безпосередньо перед єдиною незворотною дією в системі і не питає LLM
взагалі — тільки факти з domain/bugs.py і domain/release_status.py."""

from domain.bugs import open_high_priority_count
from domain.release_status import get_release_status


def check_release_go_live(release: str) -> dict:
    """allow / deny перед confirm_release_go_live. Fail-closed: невідомий
    реліз або помилка читання даних означає deny, не allow."""
    try:
        if not isinstance(release, str) or not release.strip():
            return {"decision": "deny",
                    "reason": "назва релізу порожня або має неправильний тип"}

        # Відомий реліз — лише той, що є в RELEASES; самих багів недостатньо.
        if "error" in get_release_status(release):
            return {"decision": "deny", "reason": f"невідомий реліз {release}"}

        open_count = open_high_priority_count(release)
        if open_count > 0:
            return {"decision": "deny",
                    "reason": f"{open_count} відкритих P0/P1 баг(ів) у релізі {release}"}
    except Exception:
        return {"decision": "deny", "reason": "не вдалося перевірити дані релізу"}

    return {"decision": "allow", "reason": "немає відкритих P0/P1 багів"}

"""Шар 2: правило перед виконанням дії — звичайний код, не LLM.

Це найважливіший шар для нашого домену: навіть якщо роутер, спеціаліст
і критик усі помилились (чи їх обдурили ін'єкцією), ця перевірка стоїть
безпосередньо перед єдиною незворотною дією в системі і не питає LLM
взагалі — тільки факти з domain/bugs.py."""

from domain.bugs import open_high_priority_count


def check_release_go_live(release: str) -> dict:
    """allow / deny перед confirm_release_go_live. Fail-closed: помилка
    визначення релізу теж означає deny, не allow."""
    try:
        open_count = open_high_priority_count(release)
    except Exception:
        return {"decision": "deny", "reason": "не вдалося перевірити баги релізу"}

    if open_count > 0:
        return {"decision": "deny",
                "reason": f"{open_count} відкритих P0/P1 баг(ів) у релізі {release}"}
    return {"decision": "allow", "reason": "немає відкритих P0/P1 багів"}

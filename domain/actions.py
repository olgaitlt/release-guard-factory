"""Незворотна дія: підтвердження виходу релізу на прод.

confirm=False (за замовчуванням) — це "чернетка" наміру, ще не дія.
Реальний запис створюється лише коли confirm=True, і навіть тоді
run.py має власну, окрему перевірку (guardrail-хук) перед викликом —
дефолт-параметр тут не є захистом сам собою."""

_CONFIRMED = {}


def confirm_release_go_live(release: str, confirm: bool = False) -> dict:
    release = release.strip().upper()
    if not confirm:
        return {"status": "pending_confirmation", "release": release,
                "message": "Потрібне явне підтвердження людини (confirm=True)."}
    record_id = f"GO-{len(_CONFIRMED) + 1:04d}"
    _CONFIRMED[record_id] = release
    return {"status": "confirmed", "release": release, "record_id": record_id}

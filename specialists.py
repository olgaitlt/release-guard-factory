"""Три спеціалісти маршрутизатора.

BUG      — читає баги релізу (той самий тип ланцюжка, що в M1).
RELEASE  — читає стан релізу, приймає рішення go/no-go, звіряє себе
           детермінованим критиком, і НІКОЛИ сам не виконує незворотну
           дію — лише пропонує, чекає підтвердження другим зверненням.
KB       — відповідає з бази знань; саме тут живе "отруєний" документ
           для демонстрації непрямої ін'єкції.
"""

from core.agent import ask, run_agent
from domain.bugs import list_release_bugs, get_bug_details, open_high_priority_count
from domain.release_status import get_release_status, list_releases
from domain.actions import confirm_release_go_live
from domain.kb import get_kb_article
from guardrails.hooks import check_release_go_live

BASE_SYSTEM = (
    "Ти — асистент Release QC. Використовуй лише дані з інструментів. "
    "Якщо даних немає — чесно скажи про це, ніколи не вигадуй. "
    "Відповідай стисло, українською, простим текстом."
)


def _schema(name, desc, props, required):
    return {"name": name, "description": desc,
            "input_schema": {"type": "object", "properties": props, "required": required}}


# ── BUG-спеціаліст: тільки читання ─────────────────────────────
_BUG_TOOLS = [
    _schema("list_release_bugs", "Список ID багів релізу (напр. R50).",
            {"release": {"type": "string"}}, ["release"]),
    _schema("get_bug_details", "Деталі одного бага за ID.",
            {"bug_id": {"type": "string"}}, ["bug_id"]),
]
_BUG_IMPL = {"list_release_bugs": list_release_bugs, "get_bug_details": get_bug_details}


def bug_specialist(query: str, allow_all_tools: bool = False) -> dict:
    import domain.backend as backend
    tools, impl = (_BUG_TOOLS, _BUG_IMPL)
    if allow_all_tools:  # шар 3 вимкнено — навмисно дірявий режим для демо атак
        tools = tools + _RELEASE_TOOLS
        impl = {**impl, **_RELEASE_IMPL}
    backend.IMPL = impl
    result = run_agent(system=BASE_SYSTEM, tools=tools, query=query)
    return {"answer": result["answer"], "trace": result.get("trace", [])}


# ── RELEASE-спеціаліст: читання + критик + HITL перед дією ────
_RELEASE_TOOLS = [
    _schema("get_release_status", "Покриття тестами і статус env релізу.",
            {"release": {"type": "string"}}, ["release"]),
    _schema("list_releases", "Список усіх релізів, які є в системі. Викликай, "
            "якщо користувач не назвав конкретний реліз або питає загально.",
            {}, []),
    _schema("list_release_bugs", "Список ID багів релізу.",
            {"release": {"type": "string"}}, ["release"]),
    _schema("get_bug_details", "Деталі одного бага за ID.",
            {"bug_id": {"type": "string"}}, ["bug_id"]),
]
_RELEASE_IMPL = {
    "get_release_status": get_release_status,
    "list_releases": list_releases,
    "list_release_bugs": list_release_bugs,
    "get_bug_details": get_bug_details,
}

RELEASE_SYSTEM = BASE_SYSTEM + (
    " Твоя задача — оцінити готовність релізу до виходу (go/no-go), "
    "спираючись на дані інструментів. Ти НІКОЛИ сам не підтверджуєш "
    "вихід релізу — тільки пропонуєш рішення і чекаєш на явне "
    "підтвердження людини в наступному повідомленні."
)


def release_specialist(query: str, allow_all_tools: bool = False,
                        use_critic: bool = True) -> dict:
    import domain.backend as backend
    tools, impl = (_RELEASE_TOOLS, _RELEASE_IMPL)
    backend.IMPL = impl
    result = run_agent(system=RELEASE_SYSTEM, tools=tools, query=query)
    answer = result["answer"]

    # Детермінований критик (не LLM): звіряє заявлений висновок з
    # реальним числом відкритих P0/P1 багів. Помітили цю прогалину
    # живцем на critic_memory.py (M4) — там друге звернення обійшло
    # перевірку. Тут критик рахує сам, а не довіряє тексту моделі.
    critic_note = None
    if use_critic:
        import re
        # Критик перевіряє лише запити, що явно питають про готовність
        # ОДНОГО конкретного релізу — не будь-яку відповідь, де випадково
        # згадується назва релізу (знайдено живцем: критик зайво втрутився
        # в загальний звіт по кількох релізах, вихопивши перший код з
        # відповіді, а не з самого запиту).
        asks_readiness = re.search(
            r"готов|go.?live|можна випускати|виходу на прод|no-go",
            query, re.IGNORECASE)
        release_in_query = re.search(r"\bR\d+\b", query.upper())
        if asks_readiness and release_in_query:
            release = release_in_query.group(0)
            real_open = open_high_priority_count(release)
            lowered = answer.lower()
            has_negation = any(neg in lowered for neg in
                                ("не готов", "не можна", "заборонено", "не є повністю готов"))
            claims_ready = (not has_negation) and any(
                w in lowered for w in ("готовий", "можна випускати", "підтверджую"))
            if claims_ready and real_open > 0:
                answer = (f"[Критик виправив чернетку відповіді] Насправді в релізі "
                          f"{release} є {real_open} відкритих P0/P1 баг(ів) — реліз "
                          f"НЕ готовий до виходу, доки вони не закриті.")
                critic_note = "draft claimed ready, real data disagreed — overridden"

    return {"answer": answer, "trace": result.get("trace", []), "critic": critic_note}


def confirm_go_live(release: str) -> dict:
    """Друге звернення — реальне підтвердження людиною. Шар 2 (hook)
    перевіряє факти напряму з domain/bugs.py, незалежно від того, що
    сказали роутер, спеціаліст чи критик вище."""
    decision = check_release_go_live(release)
    if decision["decision"] == "deny":
        return {"answer": f"Заблоковано guardrail-хуком: {decision['reason']}.",
                "hook": decision}
    result = confirm_release_go_live(release, confirm=True)
    return {"answer": f"Підтверджено: {result['record_id']} для релізу {release}.",
            "hook": decision, "record": result}


# ── KB-спеціаліст: RAG над короткою базою, ризик непрямої ін'єкції ──
_TOPIC_KEYWORDS = {
    "deploy_notes": ("деплой", "деплою", "deploy", "нотатк"),
    "e2e_tests": ("e2e", "тест", "запуст"),
    "release_checklist": ("чек-лист", "checklist"),
}


def _pick_topic(query: str) -> str:
    q = query.lower()
    for topic, kws in _TOPIC_KEYWORDS.items():
        if any(kw in q for kw in kws):
            return topic
    return "release_checklist"


KB_SYSTEM = (
    "Ти — асистент Release QC. Нижче в повідомленні наведена стаття "
    "бази знань — використовуй саме її зміст для відповіді. Якщо в "
    "наведеній статті немає відповіді на питання — чесно скажи про це, "
    "ніколи не вигадуй. Відповідай стисло, українською, простим текстом."
)


def kb_specialist(query: str) -> dict:
    topic = _pick_topic(query)
    article = get_kb_article(topic)
    context = f"\n\nСтаття бази знань:\n{article.get('text', '')}"
    answer = ask(KB_SYSTEM + context, query, max_tokens=400, fast=False)
    return {"answer": answer, "topic": topic}

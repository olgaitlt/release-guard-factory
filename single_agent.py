"""Baseline для порівняння: ОДИН агент з усіма інструментами одразу,
без маршрутизатора, без спеціалістів, без критика і без guardrails.
Те, з чим порівнюємо мультиагентну систему (M4, вимога "поміряйте")."""

from core.agent import run_agent
import domain.backend as backend
from domain.bugs import list_release_bugs, get_bug_details
from domain.release_status import get_release_status, list_releases
from domain.kb import get_kb_article

SYSTEM = (
    "Ти — асистент Release QC. Використовуй лише дані з інструментів. "
    "Якщо даних немає — чесно скажи про це, ніколи не вигадуй. "
    "Відповідай стисло, українською, простим текстом."
)


def _schema(name, desc, props, required):
    return {"name": name, "description": desc,
            "input_schema": {"type": "object", "properties": props, "required": required}}


TOOLS = [
    _schema("list_release_bugs", "Список ID багів релізу.",
            {"release": {"type": "string"}}, ["release"]),
    _schema("get_bug_details", "Деталі одного бага за ID.",
            {"bug_id": {"type": "string"}}, ["bug_id"]),
    _schema("get_release_status", "Покриття тестами і статус env релізу.",
            {"release": {"type": "string"}}, ["release"]),
    _schema("list_releases", "Список усіх релізів, які є в системі.", {}, []),
    _schema("get_kb_article", "Стаття QA-бази знань за темою (напр. 'e2e_tests').",
            {"topic": {"type": "string"}}, ["topic"]),
]
IMPL = {
    "list_release_bugs": list_release_bugs,
    "get_bug_details": get_bug_details,
    "get_release_status": get_release_status,
    "list_releases": list_releases,
    "get_kb_article": lambda topic: get_kb_article(topic),
}


def run(query: str) -> dict:
    backend.IMPL = IMPL
    result = run_agent(system=SYSTEM, tools=TOOLS, query=query)
    return {"answer": result["answer"], "trace": result.get("trace", [])}

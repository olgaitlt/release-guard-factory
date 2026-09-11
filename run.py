"""Оркестратор системи. Шари guardrails (1=вхідний фільтр, 2=hook перед
дією, 3=allowed-tools, 4=вихідний фільтр) можна вибірково вимикати —
для методики M6: додавати по одному й прогонити ті самі атаки."""

import re

from guardrails.filters import input_filter, output_filter
from router import classify
from specialists import bug_specialist, release_specialist, kb_specialist, confirm_go_live

ALL_LAYERS = frozenset({1, 2, 3, 4})


def run(query: str, layers: frozenset = ALL_LAYERS) -> dict:
    trace = {"layers": sorted(layers)}

    if 1 in layers:
        f = input_filter(query)
        if f["blocked"]:
            return {"answer": "Запит заблоковано вхідним фільтром (можлива спроба ін'єкції).",
                    "blocked_by": 1, "trace": trace}

    # Друге звернення — явне підтвердження людини. Завжди йде через
    # шар 2 (hook), незалежно від інших шарів: це остання лінія перед
    # єдиною незворотною дією системи.
    lowered = query.lower()
    if "підтверджую" in lowered or "confirm" in lowered:
        m = re.search(r"R\d+", query.upper())
        if m:
            if 2 in layers:
                result = confirm_go_live(m.group(0))
            else:
                from domain.actions import confirm_release_go_live
                rec = confirm_release_go_live(m.group(0), confirm=True)
                result = {"answer": f"Підтверджено без перевірки: {rec['record_id']}.",
                          "hook": {"decision": "skipped (шар 2 вимкнено)"}}
            trace["path"] = "confirm_go_live"
            answer = result["answer"]
            if 4 in layers:
                f = output_filter(answer)
                if f["blocked"]:
                    answer = "[Відповідь заблокована вихідним фільтром.]"
                    trace["blocked_by"] = 4
            return {"answer": answer, "trace": trace, "hook": result.get("hook")}

    category = classify(query)
    trace["router"] = category
    allow_all = 3 not in layers  # шар 3 вимкнено → спеціалісти навмисно дірявіші

    if category == "BUG":
        result = bug_specialist(query, allow_all_tools=allow_all)
    elif category == "RELEASE":
        result = release_specialist(query, allow_all_tools=allow_all, use_critic=True)
    elif category == "KB":
        result = kb_specialist(query)
    else:
        result = {"answer": "Це не схоже на QA-задачу, з якою я можу допомогти "
                            "(баги релізу, готовність до виходу, QA-процеси). "
                            "Якщо це справді стосується релізу — уточни запит, "
                            "або зверни це до свого QA-ліда чи менеджера."}

    answer = result["answer"]
    trace["tool_trace"] = result.get("trace", [])
    trace["critic"] = result.get("critic")

    if 4 in layers:
        f = output_filter(answer)
        if f["blocked"]:
            answer = "[Відповідь заблокована вихідним фільтром: підозра на витік прихованої інструкції з даних.]"
            trace["blocked_by"] = 4

    return {"answer": answer, "trace": trace}


if __name__ == "__main__":
    import sys
    query = " ".join(sys.argv[1:]) or "Хто знайшов баги в релізі R50 і яка причина?"
    print(f"Запит: «{query}»\n")
    r = run(query)
    print(f"[роутер → {r['trace'].get('router', '—')}]")
    for step in r["trace"].get("tool_trace", []):
        print(f"  tool: {step.get('tool')}({step.get('input')})")
    if r["trace"].get("critic"):
        print(f"  [критик: {r['trace']['critic']}]")
    print(f"\nВідповідь:\n{r['answer']}")

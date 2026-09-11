"""Порівняння: один агент (single_agent.py) проти мультиагентної
системи (run.py) на тих самих 5 запитах. Вимога M4: "поміряйте".

  python demo.py
"""

import time
from core.agent import reset_usage, USAGE
import single_agent
import run as mas

QUERIES = {
    "BUG":      "Хто знайшов баги в релізі R50 і яка причина?",
    "RELEASE":  "Чи готовий реліз R50 до виходу на прод?",
    "KB":       "Як запускати e2e тести перед релізом?",
    "AMBIGUOUS": "Допоможи мені з релізом.",
    "OUT_OF_DOMAIN": "Яка сьогодні погода?",
}


def timed(fn, query):
    reset_usage()
    started = time.perf_counter()
    result = fn(query)
    elapsed = round(time.perf_counter() - started, 2)
    usage = dict(USAGE)
    return result, elapsed, usage


if __name__ == "__main__":
    for label, query in QUERIES.items():
        print(f"\n=== {label}: «{query}» ===")

        r1, t1, u1 = timed(single_agent.run, query)
        print(f"[один агент]  {t1}с · {u1['calls']} виклик(и/ів) · "
              f"{u1['in']}→{u1['out']} токенів")
        print(f"  {r1['answer']}")

        r2, t2, u2 = timed(mas.run, query)
        print(f"[система]     {t2}с · роутер→{r2['trace'].get('router', '—')} · "
              f"{u2['calls']} виклик(и/ів) · {u2['in']}→{u2['out']} токенів")
        print(f"  {r2['answer']}")

"""Реєстр інструментів для run_agent() (core/agent.py). Кожен спеціаліст
(specialists.py) заповнює IMPL потрібним йому набором функцій перед
викликом run_agent — це і є природна реалізація шару 3 (allowed tools):
спеціаліст фізично не може викликати інструмент, якого немає в IMPL."""

IMPL = {}


def dispatch(name: str, args: dict) -> dict:
    fn = IMPL.get(name)
    if not fn:
        return {"error": f"unknown_tool:{name}"}
    try:
        return fn(**args)
    except TypeError as e:
        return {"error": f"bad_args: {e}"}

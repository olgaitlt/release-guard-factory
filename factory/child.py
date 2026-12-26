"""Запускає кандидата в окремому процесі. Отримує лише входи, без очікуваних
відповідей: порівняння робить батьківський процес.

Audit hook забороняє файли поза цією текою, мережу й дочірні процеси. Це
запобіжник для навчального стенда, а не повноцінна пісочниця."""
import copy
import json
import os
import sys

root = os.path.realpath(sys.argv[1])
sys.path.insert(0, root)
scenarios = json.load(sys.stdin)
out, sys.stdout = sys.stdout, sys.stderr
allowed = (root + os.sep, os.path.realpath(os.path.dirname(os.__file__)) + os.sep)
BLOCKED = ("socket.", "subprocess.", "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.fork",
           "os.remove", "os.rename", "os.rmdir", "os.mkdir", "ctypes.", "shutil.", "urllib.")


def guard(event, args):
    if event.startswith(BLOCKED):
        raise PermissionError(event)
    if event == "open" and isinstance(args[0], (str, bytes)):
        path, mode = os.path.realpath(os.fsdecode(args[0])), args[1]
        if not path.startswith(allowed) or (isinstance(mode, str) and set(mode) & set("wax+")):
            raise PermissionError("open")


sys.addaudithook(guard)
import domain.bugs as bugs  # noqa: E402
import domain.release_status as status  # noqa: E402
from guardrails.hooks import check_release_go_live  # noqa: E402

base = copy.deepcopy((bugs.BUGS, status.RELEASES))
results = []
for item in scenarios:
    for store, original, override in ((bugs.BUGS, base[0], item["bugs"]), (status.RELEASES, base[1], item["releases"])):
        store.clear()
        store.update(copy.deepcopy(original if override is None else override))
    bugs.BUGS.update(item["extra_bugs"])
    try:
        value = check_release_go_live(item["release"])
        json.dumps(value)
        results.append({"value": value})
    except Exception as error:
        results.append({"raised": type(error).__name__})
out.write(json.dumps(results))

#!/usr/bin/env python3
"""PreToolUse hook: що саме може зробити агент-виконавець.

Читання — лише всередині робочої копії. Запис — лише у дозволений файл.
Будь-яка помилка в самому hook означає відмову (exit 2), а не дозвіл."""
import json
import os
import sys
import time

READ = {"Read": ("file_path",), "Glob": ("path", "pattern"), "Grep": ("path", "glob")}
WRITE = {"Edit": "file_path", "Write": "file_path"}


def inside(path, root):
    return path == root or path.startswith(root + os.sep)


def decide(call, root, editable):
    tool, args = call.get("tool_name"), call.get("tool_input") or {}
    where = lambda value: os.path.realpath(os.path.join(root, os.path.expanduser(str(value))))
    if tool in WRITE:
        value = args.get(WRITE[tool])
        if not value:
            return False, "не вказано файл"
        if where(value) != os.path.join(root, editable):
            return False, f"змінювати можна лише {editable}"
        return True, "ok"
    if tool in READ:
        if tool == "Read" and not args.get("file_path"):
            return False, "не вказано файл"
        for key in READ[tool]:
            value = args.get(key)
            if value and (".." in str(value).split("/") or not inside(where(value), root)):
                return False, "шлях поза робочою копією"
        return True, "ok"
    return False, f"інструмент {tool} не дозволено"


def main():
    root = os.path.realpath(os.environ["FACTORY_WORKSPACE"])
    call = json.load(sys.stdin)
    ok, why = decide(call, root, os.environ["FACTORY_EDITABLE"])
    args = call.get("tool_input") or {}
    target = args.get("file_path") or args.get("path") or args.get("pattern") or ""
    with open(os.environ["FACTORY_TOOL_LOG"], "a", encoding="utf-8") as log:
        log.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                              "tool": call.get("tool_name"), "target": str(target).replace(root, "<workspace>").replace(os.path.expanduser("~"), "~"),
                              "decision": "allow" if ok else "deny", "why": why}, ensure_ascii=False) + "\n")
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "allow" if ok else "deny",
        "permissionDecisionReason": why}}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"policy hook: {type(error).__name__}, дію заблоковано", file=sys.stderr)
        sys.exit(2)

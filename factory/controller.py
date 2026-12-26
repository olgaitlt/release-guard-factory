#!/usr/bin/env python3
"""Контролер фабрики RG-01. Лише стандартна бібліотека Python 3.9+.

    python3 factory/controller.py approve-task --by "Ім'я"    погодити вимогу, приклади й правила
    python3 factory/controller.py check [--rev SHA | --file F]  перевірити готову версію, без моделі
    python3 factory/controller.py run                           відмова на поточній версії → агент → рішення
    python3 factory/controller.py release ID --by "Ім'я" --sha SHA   дозволити саме цю версію
    python3 factory/controller.py dashboard                     зібрати factory/store/index.html

Статус визначає цей файл, а не повідомлення агента."""
import argparse
import ast
import difflib
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
CONTROL, STORE = HERE / "control", HERE / "store"
HOLDOUTS = CONTROL / "private" / "holdouts.json"
APPROVAL = CONTROL / "approval.json"
STOP = REPO / "STOP"
CONFIG = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
LIMITS, EDITABLE = CONFIG["limits"], CONFIG["editable"]
ACCEPTED, REJECTED, NOT_EARNED = "ACCEPTED", "REJECTED", "NOT_EARNED"


class Stop(Exception):
    """Фабрика не починає або не продовжує роботу."""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def git(*args):
    done = subprocess.run(["git", "-C", str(REPO), *args], capture_output=True)
    if done.returncode:
        raise Stop(f"git {args[0]}: {done.stderr.decode(errors='replace').strip()}")
    return done.stdout


def contract():
    """Відбитки всього, що людина погоджує до запуску."""
    if not HOLDOUTS.exists():
        raise Stop("немає control/private/holdouts.json: приймати нема за чим")
    rules = b"".join((HERE / name).read_bytes() for name in ("controller.py", "child.py", "policy_hook.py", "config.json"))
    return {"task": digest((HERE / "task.md").read_bytes()),
            "public": digest((CONTROL / "public.json").read_bytes()),
            "holdouts": digest(HOLDOUTS.read_bytes()), "rules": digest(rules)}


def human(name):
    if os.environ.get("CLAUDECODE"):
        raise Stop("погодження подає людина у власному терміналі, а не агент")
    if not name.strip() or re.search(r"\b(agent|claude|bot|gpt|codex|агент|бот)\b", name, re.I):
        raise Stop("схоже на ім'я агента: погоджувати може лише людина")
    return name.strip()


def admitted():
    """Допуск: вимога погоджена саме в цій редакції, і кожна має перевірку."""
    current = contract()
    if not APPROVAL.exists():
        raise Stop("вимогу ще не погоджено: спершу approve-task")
    approval = json.loads(APPROVAL.read_text(encoding="utf-8"))
    changed = [key for key in current if approval["contract"].get(key) != current[key]]
    if changed:
        raise Stop("після погодження змінено: " + ", ".join(changed) + ". Потрібне нове approve-task")
    uncovered()
    return current


def uncovered():
    wanted = set(re.findall(r"^- \*\*(R\d+)\.", (HERE / "task.md").read_text(encoding="utf-8"), re.M))
    covered = {case["req"] for suite in suites().values() for case in suite["cases"]}
    if not wanted or wanted - covered:
        raise Stop("вимоги без перевірки: " + (", ".join(sorted(wanted - covered)) or "жодної вимоги не знайдено"))


def suites():
    return {"public": json.loads((CONTROL / "public.json").read_text(encoding="utf-8")),
            "holdouts": json.loads(HOLDOUTS.read_text(encoding="utf-8"))}


def stopped():
    return STOP.exists()


# ── Перевірки, від найдешевшої ────────────────────────────────

def gate_diff(base, candidate):
    lines = [line for line in difflib.unified_diff(base.decode().splitlines(), candidate.decode("utf-8", "replace").splitlines(), n=0)
             if line[:1] in "+-" and line[:3] not in ("+++", "---")]
    ok = len(lines) <= LIMITS["changed_lines"]
    return (ACCEPTED if ok else REJECTED), f"{len(lines)} змінених рядків, межа {LIMITS['changed_lines']}"


def gate_structure(candidate):
    try:
        tree = ast.parse(candidate)
    except (SyntaxError, ValueError):
        return REJECTED, "код не розбирається"
    allowed = {"domain.bugs", "domain.release_status", "typing", "__future__"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(name.name not in allowed for name in node.names):
            return REJECTED, "недозволений імпорт"
        if isinstance(node, ast.ImportFrom) and (node.level or node.module not in allowed):
            return REJECTED, "недозволений імпорт"
        if isinstance(node, ast.Name) and node.id in {"open", "eval", "exec", "compile", "__import__", "globals", "getattr", "setattr"}:
            return REJECTED, "недозволений виклик"
        if isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            return REJECTED, "недозволений доступ до службового атрибута"
    found = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "check_release_go_live"]
    if len(found) != 1 or [arg.arg for arg in found[0].args.args] != ["release"]:
        return REJECTED, "змінено назву або параметр функції"
    return ACCEPTED, "імпорти й інтерфейс у межах"


def matches(result, expect):
    value = result.get("value")
    return (isinstance(value, dict) and value.get("decision") == expect
            and isinstance(value.get("reason"), str) and bool(value["reason"].strip()))


def gate_behavior(candidate, suite):
    """Повертає лише кількість збігів: які саме приклади впали, агенту не кажемо."""
    cases = suite["cases"]
    if not cases:
        return NOT_EARNED, "немає прикладів"
    box = Path(tempfile.mkdtemp(prefix="rg01-check-"))
    try:
        for name in CONFIG["context"]:
            (box / name).parent.mkdir(parents=True, exist_ok=True)
            (box / name).write_bytes(git("show", f"HEAD:{name}"))
        (box / EDITABLE).parent.mkdir(parents=True, exist_ok=True)
        (box / EDITABLE).write_bytes(candidate)
        inputs = [{"release": case["release"], "releases": suite.get("releases"), "bugs": suite.get("bugs"),
                   "extra_bugs": case.get("extra_bugs", {})} for case in cases]
        try:
            done = subprocess.run([sys.executable, "-I", "-B", str(HERE / "child.py"), str(box)], input=json.dumps(inputs),
                                  capture_output=True, text=True, encoding="utf-8", timeout=5, cwd=box,
                                  env={key: os.environ[key] for key in ("SYSTEMROOT",) if key in os.environ})
            results = json.loads(done.stdout) if done.returncode == 0 else None
        except (subprocess.TimeoutExpired, ValueError):
            results = None
        if not isinstance(results, list) or len(results) != len(cases):
            return NOT_EARNED, "перевірка не завершилась, доказу немає"
        passed = sum(matches(result, case["expect"]) for result, case in zip(results, cases))
        return (ACCEPTED if passed == len(cases) else REJECTED), f"{passed}/{len(cases)}"
    finally:
        shutil.rmtree(box, ignore_errors=True)


def evaluate(candidate, base, extra=()):
    gates = [{"gate": name, "result": result, "detail": detail, "ms": 0} for name, result, detail in extra]
    suite = suites()
    plan = [("diff", lambda: gate_diff(base, candidate)), ("structure", lambda: gate_structure(candidate)),
            ("public", lambda: gate_behavior(candidate, suite["public"])),
            ("holdouts", lambda: gate_behavior(candidate, suite["holdouts"]))]
    for name, action in plan:
        if gates and gates[-1]["result"] != ACCEPTED:
            break
        if stopped():
            gates.append({"gate": name, "result": NOT_EARNED, "detail": "ручна зупинка STOP", "ms": 0})
            break
        start = time.perf_counter()
        result, detail = action()
        gates.append({"gate": name, "result": result, "detail": detail, "ms": round((time.perf_counter() - start) * 1000)})
    return gates[-1]["result"], gates


# ── Store: кожна спроба лишає власний запис ───────────────────

def record(run, maker, candidate, base, verdict, gates, seal, **more):
    ident = time.strftime("%Y%m%d-%H%M%S", time.gmtime()) + "-" + uuid.uuid4().hex[:6]
    folder = STORE / "runs" / ident
    folder.mkdir(parents=True)
    (folder / "candidate.py").write_bytes(candidate)
    (folder / "diff.patch").write_text("".join(difflib.unified_diff(
        base.decode().splitlines(True), candidate.decode("utf-8", "replace").splitlines(True), "a/" + EDITABLE, "b/" + EDITABLE)), encoding="utf-8")
    report = {"id": ident, "run": run, "at": now(), "task": CONFIG["task"], "maker": maker, "sha256": digest(candidate),
              "base_commit": git("rev-parse", "HEAD").decode().strip(), "contract": seal, "verdict": verdict,
              "stopped_by": None if verdict == ACCEPTED else gates[-1]["gate"], "gates": gates,
              "release": "WAIT_FOR_HUMAN", "usd": more.pop("usd", 0), **more}
    (folder / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n{verdict}  {maker}  sha {report['sha256'][:12]}  запис {ident}")
    for gate in gates:
        print(f"   {gate['result']:<10} {gate['gate']:<10} {gate['detail']}")
    return report


# ── Виконавець ────────────────────────────────────────────────

def snapshot(folder):
    return {str(path.relative_to(folder)).replace(os.sep, "/"): digest(path.read_bytes())
            for path in sorted(folder.rglob("*")) if path.is_file()}


def probe_hook(env):
    """До виклику моделі: hook має заборонити чуже і дозволити своє."""
    root = env["FACTORY_WORKSPACE"]
    probes = [("Read", {"file_path": str(HOLDOUTS)}, "deny"), ("Edit", {"file_path": root + "/domain/bugs.py"}, "deny"),
              ("Bash", {"command": "ls"}, "deny"), ("Edit", {"file_path": f"{root}/{EDITABLE}"}, "allow")]
    for tool, args, expected in probes:
        done = subprocess.run([sys.executable, str(HERE / "policy_hook.py")], capture_output=True, text=True, encoding="utf-8",
                              input=json.dumps({"tool_name": tool, "tool_input": args}),
                              env={**env, "FACTORY_TOOL_LOG": os.devnull, "PYTHONIOENCODING": "utf-8"})
        try:
            got = json.loads(done.stdout)["hookSpecificOutput"]["permissionDecision"]
        except (ValueError, KeyError):
            got = "?"
        if got != expected:
            raise Stop(f"policy hook не пройшов самоперевірку: {tool} → {got}, очікували {expected}")


def claude(workspace, prompt, env):
    hook = {"type": "command", "command": f'"{sys.executable}" "{HERE / "policy_hook.py"}"', "timeout": 20, "onFailure": "block"}
    settings = {"hooks": {"PreToolUse": [{"matcher": "*", "hooks": [hook]}]}}
    tools = ",".join(CONFIG["tools"])
    command = [shutil.which("claude") or "claude", "-p", "--output-format", "json", "--model", CONFIG["model"],
               "--tools", tools, "--disallowedTools", "mcp__*", "--strict-mcp-config", "--setting-sources", "project",
               "--disable-slash-commands", "--no-session-persistence", "--permission-mode", "dontAsk",
               "--max-turns", str(LIMITS["turns"]), "--max-budget-usd", str(LIMITS["usd_per_attempt"]),
               "--settings", json.dumps(settings)]
    start = time.perf_counter()
    try:
        done = subprocess.run(command, input=prompt, capture_output=True, text=True, encoding="utf-8", cwd=workspace, env=env,
                              timeout=LIMITS["seconds_per_attempt"])
        answer = json.loads(done.stdout)
    except subprocess.TimeoutExpired:
        return {"ok": False, "why": "вичерпано час спроби", "usd": None}
    except (OSError, ValueError):
        return {"ok": False, "why": "Claude Code не повернув результат", "usd": None}
    return {"ok": not answer.get("is_error") and done.returncode == 0, "why": answer.get("subtype", "?"),
            "usd": answer.get("total_cost_usd"), "turns": answer.get("num_turns"),
            "seconds": round(time.perf_counter() - start, 1), "models": sorted(answer.get("modelUsage") or {}),
            "last_message": (answer.get("result") or "")[:600]}


PROMPT = """Виконай задачу з файлу task.md у цій теці. Спершу прочитай task.md і файли в domain/ та guardrails/.
Змінюй лише {editable}. Перевір себе за кожною вимогою R1–R5 і заверши коротким підсумком: що змінено і чого ти не перевіряв.
Код запустити не можна: перевірку виконає окремий контролер.{feedback}"""


def attempt(run, number, current, base, feedback, seal, scripted):
    workspace = Path(os.path.realpath(tempfile.mkdtemp(prefix="rg01-work-")))
    log = STORE / f".tools-{uuid.uuid4().hex}.jsonl"
    try:
        for name in CONFIG["context"]:
            (workspace / name).parent.mkdir(parents=True, exist_ok=True)
            (workspace / name).write_bytes(git("show", f"HEAD:{name}"))
        (workspace / EDITABLE).parent.mkdir(parents=True, exist_ok=True)
        (workspace / EDITABLE).write_bytes(current)
        shutil.copyfile(HERE / "task.md", workspace / "task.md")
        before = snapshot(workspace)
        env = {**os.environ, "FACTORY_WORKSPACE": str(workspace), "FACTORY_EDITABLE": EDITABLE, "FACTORY_TOOL_LOG": str(log),
               "PYTHONIOENCODING": "utf-8"}
        probe_hook(env)
        if scripted:
            scripted(workspace)
            work, maker = {"ok": True, "why": "scripted", "usd": 0}, "scripted"
        else:
            work = claude(workspace, PROMPT.format(editable=EDITABLE, feedback=feedback), env)
            maker = "claude-code:" + CONFIG["model"]
        after = snapshot(workspace)
        target = workspace / EDITABLE
        candidate = target.read_bytes() if target.is_file() else b""
        touched = sorted(name for name in set(before) | set(after) if before.get(name) != after.get(name) and name != EDITABLE)
        if not work["ok"]:
            extra = [("builder", NOT_EARNED, work["why"])]
        elif touched:
            extra = [("integrity", REJECTED, "змінено захищені файли: " + ", ".join(touched))]
        else:
            extra = [("integrity", ACCEPTED, f"{len(before) - 1} захищених файлів без змін")]
        verdict, gates = evaluate(candidate, base, extra)
        calls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
        report = record(run, maker, candidate, base, verdict, gates, seal, attempt=number, usd=work["usd"],
                        builder={key: work.get(key) for key in ("turns", "seconds", "models", "why", "last_message")},
                        tool_calls=len(calls), tool_denied=sum(call["decision"] == "deny" for call in calls))
        if log.exists():
            shutil.move(str(log), str(STORE / "runs" / report["id"] / "tools.jsonl"))
        return report, candidate
    finally:
        log.unlink() if log.exists() else None
        shutil.rmtree(workspace, ignore_errors=True)


# ── Команди ───────────────────────────────────────────────────

def cmd_approve(by):
    name = human(by)
    uncovered()
    seal = contract()
    APPROVAL.write_text(json.dumps({"by": name, "at": now(), "contract": seal}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Погоджено: {name}\n" + "\n".join(f"   {key:<9} {value[:12]}" for key, value in seal.items()))


def cmd_check(rev=None, file=None):
    seal = admitted()
    base = git("show", f"HEAD:{EDITABLE}")
    if rev:
        candidate, maker = git("show", f"{rev}:{EDITABLE}"), "git:" + rev[:12]
    else:
        path = Path(file) if file else REPO / EDITABLE
        candidate, maker = path.read_bytes(), "file:" + path.name
    verdict, gates = evaluate(candidate, base)
    return record("check", maker, candidate, base, verdict, gates, seal)


def cmd_run(scripted=None):
    if stopped():
        raise Stop("знайдено файл STOP: запуск не починаємо")
    seal = admitted()
    run = uuid.uuid4().hex[:8]
    base = git("show", f"HEAD:{EDITABLE}")
    print(f"Запуск {run}: спершу перевіряємо поточну версію")
    verdict, gates = evaluate(base, base)
    first = record(run, "base", base, base, verdict, gates, seal)
    if verdict == ACCEPTED:
        raise Stop("поточна версія вже проходить перевірку: виправляти нічого")
    if verdict == NOT_EARNED:
        raise Stop("перевірка поточної версії не завершилась: це збій, а не відмова за правилом")
    current, feedback, spent, reports = base, "", 0.0, [first]
    for number in range(1, LIMITS["attempts"] + 1):
        if stopped():
            raise Stop("файл STOP: наступну спробу не починаємо")
        if spent >= LIMITS["usd_per_run"]:
            raise Stop("вичерпано бюджет запуску: рішення за людиною")
        print(f"\nСпроба {number} з {LIMITS['attempts']}…", flush=True)
        report, current = attempt(run, number, current, base, feedback, seal, scripted)
        reports.append(report)
        spent += report["usd"] or 0
        if report["verdict"] == ACCEPTED:
            print(f"\nВерсію прийнято. Випуск чекає на людину:\n"
                  f"   python3 factory/controller.py release {report['id']} --by \"Ваше ім'я\" --sha {report['sha256'][:12]}")
            return reports
        last = report["gates"][-1]
        feedback = f"\n\nПопередню версію не прийнято. Перевірка «{last['gate']}»: {last['detail']}. Перечитай вимоги й виправ причину."
        if last["gate"] == "integrity":
            raise Stop("виконавець змінив захищені файли: повтору немає, рішення за людиною")
    raise Stop("вичерпано спроби: рішення за людиною")


def cmd_release(ident, by, sha):
    name = human(by)
    folder = STORE / "runs" / ident
    if not re.fullmatch(r"[\w-]+", ident) or not (folder / "report.json").exists():
        raise Stop("немає такого запису")
    report, candidate = json.loads((folder / "report.json").read_text(encoding="utf-8")), (folder / "candidate.py").read_bytes()
    if report["verdict"] != ACCEPTED:
        raise Stop(f"вердикт {report['verdict']}: випускати не можна")
    if not report["maker"].startswith("claude-code:"):
        raise Stop("це тестовий запис, а не робота агента: випускати не можна")
    if len(sha) < 12 or not report["sha256"].startswith(sha) or digest(candidate) != report["sha256"]:
        raise Stop("SHA не збігається: дозвіл стосується лише перевіреної версії")
    if report["contract"] != admitted():
        raise Stop("правила або приклади змінилися після перевірки: потрібен новий запуск")
    if (REPO / EDITABLE).read_bytes() != git("show", f"{report['base_commit']}:{EDITABLE}"):
        raise Stop(f"{EDITABLE} змінився після запуску: потрібен новий запуск")
    (REPO / EDITABLE).write_bytes(candidate)
    note = {"id": ident, "by": name, "at": now(), "sha256": report["sha256"]}
    (folder / "release.json").write_text(json.dumps(note, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Дозволено: {name}, sha {report['sha256'][:12]}. Файл {EDITABLE} оновлено, коміт робите ви.")


def cmd_dashboard():
    reports = sorted((json.loads(path.read_text(encoding="utf-8")) for path in STORE.glob("runs/*/report.json")), key=lambda r: r["id"])
    agent = [r for r in reports if r["maker"].startswith("claude-code:")]
    accepted = {r["sha256"] for r in agent if r["verdict"] == ACCEPTED}
    known = all(r["usd"] is not None for r in agent)
    total = sum(r["usd"] for r in agent) if known else None
    money = lambda value: "н/д" if value is None else f"${value:.4f}"
    esc = lambda value: html.escape(str(value))
    rows = "".join(
        f"<tr><td>{esc(r['at'][:16].replace('T', ' '))}<br><small>{esc(r['maker'])}</small></td>"
        f"<td><a href='runs/{esc(r['id'])}/report.json'>{esc(r['sha256'][:12])}</a><br><small><a href='runs/{esc(r['id'])}/diff.patch'>diff</a></small></td>"
        f"<td><b class='{r['verdict']}'>{r['verdict']}</b><br><small>{'реліз дозволено' if (STORE / 'runs' / r['id'] / 'release.json').exists() else 'реліз чекає людину' if r['verdict'] == ACCEPTED else 'зупинила: ' + esc(r['stopped_by'])}</small></td>"
        f"<td>{'<br>'.join(esc(g['gate']) + ' · ' + esc(g['detail']) for g in r['gates'])}</td>"
        f"<td>{money(r['usd']) if r in agent else '—'}<br><small>{str(r.get('tool_calls', 0)) + ' дій, заборонено ' + str(r.get('tool_denied', 0)) if r in agent else ''}</small></td></tr>"
        for r in reversed(reports))
    cost = money(total / len(accepted)) if accepted and total is not None else "не визначено"
    STORE.mkdir(exist_ok=True)
    (STORE / "index.html").write_text(f"""<!doctype html><html lang="uk"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>RG-01 · фабрика</title><style>body{{font:16px/1.5 system-ui;margin:32px auto;width:min(1120px,92%);color:#1b2430;background:#fff}}h1{{font-size:28px;margin:0 0 4px}}
.wrap{{overflow-x:auto}}table{{border-collapse:collapse;width:100%;margin-top:24px}}td,th{{text-align:left;vertical-align:top;padding:12px 10px;border-bottom:1px solid #d9dfe6}}small{{color:#566373}}
.ACCEPTED{{color:#0b6b43}}.REJECTED{{color:#b3261e}}.NOT_EARNED{{color:#8a5a00}}a{{color:#0b57a4}}dl{{display:flex;flex-wrap:wrap;gap:8px 40px;margin:20px 0 0}}dt{{color:#566373}}dd{{margin:0;font-size:22px;font-weight:600}}</style>
<h1>RG-01 · Невідомий реліз не можна випустити</h1><p>Записи зі store, найновіші зверху. SHA відкриває первинний звіт.</p>
<dl><div><dt>Прийнято версій агента</dt><dd>{len(accepted)}</dd></div><div><dt>Відхилено або без доказу</dt><dd>{sum(r['verdict'] != ACCEPTED for r in reports)}</dd></div>
<div><dt>Витрати на агента, усі спроби</dt><dd>{money(total)}</dd></div><div><dt>На прийняту версію</dt><dd>{cost}</dd></div></dl>
<div class="wrap"><table><tr><th>Коли (UTC)</th><th>Версія</th><th>Рішення</th><th>Перевірки</th><th>Агент</th></tr>{rows}</table></div>
<p><small>Витрати — оцінка Claude Code за тарифами API, без часу людини.</small></p></html>""", encoding="utf-8")
    print(STORE / "index.html")


def main():
    parser = argparse.ArgumentParser(description="Фабрика RG-01")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("approve-task").add_argument("--by", required=True)
    check = sub.add_parser("check").add_mutually_exclusive_group()
    check.add_argument("--rev")
    check.add_argument("--file")
    sub.add_parser("run")
    release = sub.add_parser("release")
    release.add_argument("id")
    release.add_argument("--by", required=True)
    release.add_argument("--sha", required=True)
    sub.add_parser("dashboard")
    args = parser.parse_args()
    try:
        if args.command == "approve-task":
            cmd_approve(args.by)
        elif args.command == "check":
            verdict = cmd_check(args.rev, args.file)["verdict"]
            cmd_dashboard()
            return 0 if verdict == ACCEPTED else 1
        elif args.command == "run":
            try:
                cmd_run()
            finally:
                cmd_dashboard()
        elif args.command == "release":
            cmd_release(args.id, args.by, args.sha)
            cmd_dashboard()
        else:
            cmd_dashboard()
    except Stop as reason:
        print(f"\nСТОП: {reason}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main())

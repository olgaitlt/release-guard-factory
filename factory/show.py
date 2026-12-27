#!/usr/bin/env python3
"""Показ фабрики для відео: python3 factory/show.py

Крок за кроком запускає справжні команди фабрики й підписує, що відбувається.
Сам нічого не вирішує: вердикт дає controller.py, випуск дозволяє людина."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
RUNS = REPO / "factory" / "store" / "runs"
BASE = "947e247"
CONTROLLER = ["factory/controller.py"]
ASK = ("from guardrails.hooks import check_release_go_live as c\n"
       "for r, note in (('R99', 'такого релізу не існує'), ('R49', 'звичайний готовий реліз')):\n"
       "    print(f\"   {r} ({note}): {c(r)['decision']}\")")
BOLD, DIM, CYAN, GREEN, RED, END = "\033[1m", "\033[2m", "\033[36m", "\033[32m", "\033[31m", "\033[0m"


def screen(number, title, text):
    print("\033[2J\033[3J\033[H", end="")
    print(f"{CYAN}{BOLD}{number}. {title}{END}\n{text}\n", flush=True)


def following(hint="Enter — далі"):
    input(f"\n{DIM}{hint}{END} ")


def run(*args):
    print(f"{DIM}$ python3 {' '.join(args)}{END}", flush=True)
    return subprocess.run([sys.executable, *args], cwd=REPO).returncode


def decisions():
    print(f"{DIM}Питаємо перевірку: чи можна випускати?{END}", flush=True)
    subprocess.run([sys.executable, "-B", "-c", ASK], cwd=REPO, check=True)


def halt(text):
    print(f"\n{RED}{text}{END}")
    sys.exit(1)


def main():
    changed = subprocess.run(["git", "diff", "--quiet", BASE, "--", "guardrails/hooks.py"], cwd=REPO).returncode
    if changed:
        halt("guardrails/hooks.py уже змінено: виправляти нічого, показ не починаємо.")

    screen(1, "Задача", "Вимоги погодила людина до запуску. Агент отримує їх звичайним текстом.")
    task = (REPO / "factory" / "task.md").read_text(encoding="utf-8").split("Функція завжди")[0]
    print(re.sub(r"(?m)[*`]|^#+ ", "", task).strip())
    following()

    screen(2, "Дефект", "Про реліз R99 немає жодних даних, але система дозволяє його випустити.")
    decisions()
    following("Enter — запустити фабрику")

    screen(3, "Фабрика працює", "Спершу контролер перевіряє поточну версію. Потім агент виправляє код:\n"
           "йому доступний лише один файл, приховані приклади він не бачить.\nРішення ухвалює контролер, а не агент.")
    if run(*CONTROLLER, "run"):
        halt("Фабрика зупинилась. Нічого не видаляйте: запис збережено у factory/store.")
    report = json.loads((max(RUNS.iterdir(), key=lambda p: p.name) / "report.json").read_text(encoding="utf-8"))
    following("Enter — переглянути зміну")

    screen(4, "Людина переглядає зміну", f"Версія {report['sha256'][:12]} пройшла перевірки, але ще не випущена.")
    for line in (RUNS / report["id"] / "diff.patch").read_text(encoding="utf-8").splitlines():
        print((GREEN if line.startswith("+") else RED if line.startswith("-") else "") + line + END)
    name = input(f"\n{BOLD}Щоб дозволити випуск, введіть ім'я та прізвище (порожньо — не випускати):{END} ").strip()
    if not name:
        halt("Випуск не дозволено.")

    screen(5, "Випуск", "Дозвіл діє лише для цієї версії коду.")
    if run(*CONTROLLER, "release", report["id"], "--by", name, "--sha", report["sha256"][:12]):
        halt("Випуск не відбувся.")
    print()
    decisions()
    following()

    screen(6, "Ті самі правила для двох версій", "Стару версію контролер має відхилити, нову — прийняти. Модель тут не потрібна.")
    old = run(*CONTROLLER, "check", "--rev", BASE)
    print()
    new = run(*CONTROLLER, "check")
    if old == 1 and new == 0:
        print(f"\n{GREEN}{BOLD}Дефект заблоковано, виправлення прийнято.{END}")
    else:
        halt("Результат не такий, як очікували.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    os.chdir(REPO)
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nПоказ зупинено.")
        sys.exit(1)

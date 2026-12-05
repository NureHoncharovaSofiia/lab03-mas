"""Експеримент із відновленням запусків і матеріалами для сліпої оцінки."""
import argparse
import asyncio
import csv
import json
import random
from pathlib import Path
from time import sleep

from dotenv import dotenv_values, set_key

from run_cli import run_mode, save_result

CASES = Path(__file__).with_name("requests.json")


def bootstrap() -> None:
    config_path = Path(".env")
    if not config_path.exists():
        config_path.write_text(Path(".env.example").read_text(), encoding="utf-8")
    if dotenv_values(config_path).get("GEMINI_API_KEY"):
        return
    lab1 = Path.home() / "ai-agents" / "lab01-agents"
    previous = (
        lab1 / "manual-agent" / ".env",
        lab1 / "adk-agent" / ".env",
        lab1 / ".env",
    )
    for path in previous:
        key = dotenv_values(path).get("GEMINI_API_KEY") if path.is_file() else None
        if key:
            set_key(config_path, "GEMINI_API_KEY", key)
            print("Ключ Gemini підключено з локального файлу ЛР № 1.", flush=True)
            return
    raise SystemExit("Додайте власний ключ до локального .env і повторіть команду.")


def build_tables(records: list[tuple], output: Path) -> None:
    metrics, blind, mapping = [], [], []
    for case, mode, result in records:
        key = f"{case['id']}-{mode}"
        metrics.append((key, result["model"], result["state"]["stop_reason"],
                        sum(result["llm_calls"].values()), sum(result["tokens"].values()),
                        result["seconds"]))
    shuffled = records.copy()
    random.Random(312).shuffle(shuffled)
    for index, (case, mode, result) in enumerate(shuffled, 1):
        alias = f"R{index:02}"
        review = result["state"]["review"]
        blind.append((alias, case["id"], case["source"], case["expected"],
                      json.dumps(review, ensure_ascii=False), ""))
        mapping.append((alias, f"{case['id']}-{mode}"))
    tables = {
        "metrics.csv": (("Запуск", "Модель", "Статус", "Виклики LLM", "Токени", "Час, с"), metrics),
        "blind.csv": (("Код відповіді", "Запит", "Python", "Еталон", "Рев’ю", "Бал 0–2"), blind),
        "mapping.csv": (("Код відповіді", "Запуск"), mapping),
    }
    for name, (header, rows) in tables.items():
        with (output / name).open("w", encoding="utf-8-sig", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(header)
            writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bootstrap", action="store_true", help="Підключити локальні налаштування")
    parser.add_argument("--pause", type=float, default=2)
    args = parser.parse_args()
    if args.bootstrap:
        bootstrap()
    from app.agent import live_model
    from google.genai.errors import APIError

    model = live_model()
    output = Path("runs") / "experiment" / model.model.replace("/", "_")
    output.mkdir(parents=True, exist_ok=True)
    records = []
    for case in json.loads(CASES.read_text(encoding="utf-8")):
        for mode in ("solo", "team"):
            path = output / f"{case['id']}-{mode}.json"
            if path.exists():
                result = json.loads(path.read_text(encoding="utf-8"))
                print(f"Вже збережено: {path.name}", flush=True)
            else:
                print(f"Запуск: {path.name} · {model.model}", flush=True)
                try:
                    result = asyncio.run(run_mode(model, case["source"], mode))
                except (APIError, TimeoutError) as error:
                    key = dotenv_values(".env").get("GEMINI_API_KEY")
                    detail = str(error)
                    if key:
                        detail = detail.replace(key, "[приховано]")
                    raise SystemExit(f"Запуск зупинено: {detail}") from None
                save_result(result, path)
                sleep(max(0, args.pause))
            records.append((case, mode, result))
    build_tables(records, output)
    print(f"Експеримент завершено: {output}", flush=True)


if __name__ == "__main__":
    main()

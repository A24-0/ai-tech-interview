"""Run from server with the real provider configured. One request per reference answer."""
import asyncio
import re
from pathlib import Path

from app.api.results import evaluate
from app.infrastructure.ai import get_chat_provider
from app.infrastructure.ai.fake import FakeChatProvider
from app.infrastructure.db.models import Question

ROOT = Path(__file__).resolve().parents[3] / "docs" / "eval"


def cases():
    questions = {}
    for line in (ROOT / "README.md").read_text().splitlines():
        if re.match(r"^\| \d+ ", line):
            number, text, reference = (part.strip() for part in line.split("|")[1:4])
            questions[int(number)] = Question(text=text, expected_answer=reference,
                                              criterion="Корректность и полнота ответа")
    for group, target in [("correct", 10), ("partial", 5), ("incorrect", 0)]:
        rows = (ROOT / f"{group}.md").read_text().splitlines()
        for row in rows:
            match = re.match(r"^(\d+)\. (.+)$", row)
            if match:
                number = int(match[1])
                yield number, questions[number], match[2].split(" (нет")[0], target


async def main():
    provider = get_chat_provider()
    if isinstance(provider, FakeChatProvider):
        raise SystemExit("Для проверки оценок нужен настроенный поставщик, демонстрационный режим исключён")
    rows = list(cases())
    if len(rows) != 30 or len({(n, target) for n, _, _, target in rows}) != 30:
        raise SystemExit("Проверьте полноту эталонного набора")
    matched = 0
    for number, question, answer, target in rows:
        grade = await evaluate(provider, question, [answer])
        matched += abs(grade.score - target) <= 1
        print(number, target, grade.score)
    print(f"Совпадения {matched}/30")
    return int(matched < 24)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

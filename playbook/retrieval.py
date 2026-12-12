"""A local SQLite vector index over Markdown sections."""

from collections import Counter, defaultdict
from collections.abc import Callable
from hashlib import blake2b
import json
import math
from pathlib import Path
import re
from sqlite3 import Connection

from playbook.models import Attempt, JobStatus, Passage


HEADING = re.compile(r"^## ([^\n]+)$", re.MULTILINE)
STOP_WORDS = set("a an and are as at be by for from in is it of on or the to was with".split())


def terms(text: str) -> list[str]:
    return [word for word in re.findall(r"[a-z][a-z0-9]+", text.lower()) if word not in STOP_WORDS]


def terms_with_bigrams(text: str) -> list[str]:
    words = terms(text)
    return [*words, *(f"{left} {right}" for left, right in zip(words, words[1:]))]


def evidence_query(status: JobStatus, attempts: list[Attempt]) -> str:
    """Search using the signal and measurement names present in the MCP evidence."""
    latest = max(attempts, key=lambda attempt: attempt.number, default=None)
    signal = status.signal or (latest.signal if latest else None)
    fields = list(status.model_dump(exclude={"state", "signal", "attempt_count"}, exclude_none=True))
    if latest is not None:
        fields.extend(latest.model_dump(exclude={"number", "outcome", "signal"}, exclude_none=True))
    return " ".join(filter(None, [signal, *fields])).replace("_", " ")


def read_runbooks(directory: Path) -> list[Passage]:
    passages = []
    for path in sorted(directory.glob("*.md")):
        source = path.read_text(encoding="utf-8")
        headings = list(HEADING.finditer(source))
        for index, match in enumerate(headings):
            end = headings[index + 1].start() if index + 1 < len(headings) else len(source)
            heading = match.group(1)
            section_id = re.sub(r"[^a-z0-9]+", "-", heading.lower()).strip("-")
            passages.append(Passage(
                document_id=path.stem,
                section_id=section_id,
                heading=heading,
                passage=source[match.end():end].strip(),
            ))
    if not passages or len({(p.document_id, p.section_id) for p in passages}) != len(passages):
        raise ValueError("Runbooks require unique section headings per document")
    return passages


def embed(features: list[str], idf: dict[str, float]) -> dict[int, float]:
    values: dict[int, float] = defaultdict(float)
    for word, count in Counter(features).items():
        if word in idf:
            slot = int.from_bytes(blake2b(word.encode(), digest_size=4).digest(), "big") % 4096
            values[slot] += (1 + math.log(count)) * idf[word]
    norm = math.sqrt(sum(value ** 2 for value in values.values()))
    return {slot: value / norm for slot, value in values.items()}


class VectorIndex:
    def __init__(
        self, connection: Connection, directory: Path, *, tokenize: Callable[[str], list[str]] = terms_with_bigrams,
    ):
        self.tokenize = tokenize
        passages = read_runbooks(directory)
        corpus = [
            tokenize(f"{passage.heading} {passage.heading} {passage.passage}")
            for passage in passages
        ]
        frequencies = Counter(word for document in corpus for word in set(document))
        self.idf = {word: 1 + math.log((1 + len(corpus)) / (1 + count))
                    for word, count in frequencies.items()}
        with connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS runbook_vectors (
                    document_id TEXT, section_id TEXT, passage TEXT, embedding TEXT,
                    PRIMARY KEY (document_id, section_id)
                )
            """)
            connection.execute("DELETE FROM runbook_vectors")
            connection.executemany(
                "INSERT INTO runbook_vectors VALUES (?, ?, ?, ?)",
                [(p.document_id, p.section_id, p.model_dump_json(), json.dumps(embed(features, self.idf)))
                 for p, features in zip(passages, corpus, strict=True)],
            )

    def search(self, connection: Connection, query: str) -> tuple[list[Passage], list[str]]:
        vector = embed(self.tokenize(query), self.idf)
        matches = []
        for body, saved in connection.execute("SELECT passage, embedding FROM runbook_vectors"):
            score = sum(vector.get(int(slot), 0) * value for slot, value in json.loads(saved).items())
            if score > 0:
                matches.append((score, Passage.model_validate_json(body)))
        matches.sort(key=lambda item: (-item[0], item[1].document_id, item[1].section_id))
        documents = list(dict.fromkeys(p.document_id for _, p in matches))[:3]
        return [p for _, p in matches if p.document_id in documents], documents

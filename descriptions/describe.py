"""Write short, labeled descriptions of LCSH and LCGFT headings with a model (ADR 0010).

Not part of the installed package, which never calls a model. It uses only Python's standard
library and sends LC's public headings and notes to OpenRouter's batch service. Nothing about
an item, a book or a library goes through it.

    python -m descriptions.describe prepare DATABASE URIS WORK
    python -m descriptions.describe submit WORK NAME [--only URIS] [--group-size N]
    python -m descriptions.describe fetch WORK NAME [--keep]

- prepare: reads each heading in URIS (one identifier per line) and writes WORK/material.jsonl.
  Headings with nothing to go on (no notes, other wordings, parts or links besides broader
  headings) are written to
  WORK/thin.jsonl as "thin" by code, and are never sent. It prints an estimate.
- submit: groups the material into requests, prints an estimate, and stops if the worst case
  is over the cap in settings.toml. Otherwise it sends one batch and saves WORK/NAME.batch.json.
  --only limits it to the headings listed in a file. Needs the key in OPENROUTER_API_KEY.
- fetch: checks the batch. Once it's done, it writes WORK/NAME.descriptions.jsonl, lists any
  heading to send again in WORK/NAME.retry.txt, adds a line to WORK/calls.csv (model, prompt,
  tokens, cost, time), keeps OpenRouter's raw replies in WORK/NAME.results.jsonl, and deletes
  the batch from OpenRouter unless --keep.

Each description is stored with the model, prompt version and date, and marked as generated.
LCGFT entries also carry a fixed line from code saying they describe what an item is.
"""

import argparse
import csv
import http.client
import json
import os
import sys
import tomllib
import urllib.parse
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass, is_dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol, TextIO, cast

from metablue_vocab.search import VocabDatabase

HERE = Path(__file__).parent
SETTINGS = HERE / "settings.toml"
VOCABULARIES = frozenset({"lcsh", "lcgft"})
NOTES = {"680": "Scope note", "688": "History"}  # LC's internal notes (667, 681) are left out
MOST = 15  # other wordings shown per heading
LINKS = 10  # links of each kind shown per heading
MAX_CHARS = 600  # a longer answer is treated as unreadable
THIN = "THIN"
LCGFT_LINE = "A genre/form term: it says what an item is, not what it is about."
FINAL = frozenset({"completed", "failed", "expired", "cancelled"})
_KINDS = {
    ("lcsh", "topical"): "LCSH topic",
    ("lcsh", "geographic"): "LCSH place",
    ("lcgft", "genre_form"): "LCGFT genre/form",
}


@dataclass(frozen=True)
class Settings:
    model: str
    prompt: str
    base_url: str
    key_env: str
    group_size: int
    max_tokens_per_heading: int
    expected_tokens_per_heading: int
    input_usd_per_mtok: float
    output_usd_per_mtok: float
    cap_usd: float

    def instructions(self) -> str:
        return (HERE / f"prompt-{self.prompt}.md").read_text(encoding="utf-8")


def load_settings(path: Path = SETTINGS) -> Settings:
    return Settings(**tomllib.loads(path.read_text(encoding="utf-8")))


@dataclass(frozen=True)
class Material:
    uri: str
    label: str
    vocabulary: str
    category: str
    form: str
    lines: list[str]  # what the model sees after the heading's own line
    thin: bool


def kind_name(vocabulary: str, category: str, form: str) -> str:
    name = _KINDS.get((vocabulary, category), f"{vocabulary.upper()} {category}")
    if form == "subdivision":
        return f"{name} (a subdivision, used after another heading)"
    return name


def _labels(rows: Iterable[dict[str, Any]], key: str, most: int) -> list[str]:
    seen: list[str] = []
    for row in rows:
        label = str(row[key] or "").strip()  # a link to a heading not in the snapshot has none
        if label and label not in seen:
            seen.append(label)
    return seen[:most]


class Lookup(Protocol):
    def heading(self, uri: str) -> dict[str, object] | None: ...


def gather(vocab: Lookup, uri: str) -> Material | None:
    """A heading's material, or None if it isn't a current LCSH or LCGFT heading."""
    detail = vocab.heading(uri)
    if detail is None or detail["status"] != "current" or detail["vocabulary"] not in VOCABULARIES:
        return None
    notes = cast(list[dict[str, Any]], detail["notes"])
    variants = cast(list[dict[str, Any]], detail["variants"])
    relations = cast(list[dict[str, Any]], detail["relations"])
    narrower = cast(list[dict[str, Any]], detail["narrower"])
    lines = [
        f"{NOTES[str(note['marc_tag'])]}: {note['text']}"
        for note in notes
        if str(note["marc_tag"]) in NOTES
    ]
    found = {
        "Also called": _labels((v for v in variants if v["kind"] == "used_for"), "label", MOST),
        "Parts": _labels((r for r in relations if r["kind"] == "component"), "target_label", LINKS),
        "Broader": _labels((r for r in relations if r["kind"] == "broader"), "target_label", LINKS),
        "Narrower (some)": _labels(narrower, "label", LINKS),
        "Related": _labels((r for r in relations if r["kind"] == "related"), "target_label", LINKS),
    }
    lines += [f"{name}: {'; '.join(labels)}" for name, labels in found.items() if labels]
    vocabulary, category, form = (
        str(detail["vocabulary"]),
        str(detail["category"]),
        str(detail["form"]),
    )
    return Material(
        uri,
        str(detail["label"]),
        vocabulary,
        category,
        form,
        [f"Kind: {kind_name(vocabulary, category, form)}", *lines],
        # Only broader headings to go on: a model would just repeat the heading.
        thin=all(line.startswith("Broader: ") for line in lines),
    )


def block(short_id: str, material: Material) -> str:
    return "\n".join([f"[{short_id}] {material.label}", *material.lines])


@dataclass(frozen=True)
class Request:
    custom_id: str
    uris: dict[str, str]  # short id -> heading identifier
    body: dict[str, Any]


def requests_for(
    materials: Sequence[Material], settings: Settings, group_size: int | None = None
) -> list[Request]:
    """One request per group of headings. The instructions come first in every request,
    marked for caching, then the group's material, fenced off as data."""
    size = group_size or settings.group_size
    instructions = settings.instructions()
    requests = []
    for start in range(0, len(materials), size):
        group = materials[start : start + size]
        uris = {f"h{n}": m.uri for n, m in enumerate(group, start=1)}
        material = "\n\n".join(block(f"h{n}", m) for n, m in enumerate(group, start=1))
        body = {
            "max_tokens": settings.max_tokens_per_heading * len(group) + 100,
            "thinking": {"type": "disabled"},
            "system": [
                {"type": "text", "text": instructions, "cache_control": {"type": "ephemeral"}}
            ],
            "messages": [
                {
                    "role": "user",
                    "content": (
                        "<lc_material>\n"
                        f"{material}\n"
                        "</lc_material>\n\n"
                        f"Reply with one JSON object with these {len(group)} ids: "
                        f"{', '.join(uris)}."
                    ),
                }
            ],
        }
        requests.append(Request(f"g{start // size + 1:05d}", uris, body))
    return requests


@dataclass(frozen=True)
class Estimate:
    requests: int
    headings: int
    input_tokens: int
    expected_usd: float
    worst_usd: float


def estimate(requests: Sequence[Request], settings: Settings) -> Estimate:
    """About four characters per token. Worst case: every answer uses its whole cap."""
    characters = sum(len(json.dumps(r.body)) for r in requests)
    input_tokens = characters // 4
    headings = sum(len(r.uris) for r in requests)
    expected = headings * settings.expected_tokens_per_heading
    worst = sum(int(r.body["max_tokens"]) for r in requests)

    def usd(output_tokens: int) -> float:
        return (
            input_tokens * settings.input_usd_per_mtok
            + output_tokens * settings.output_usd_per_mtok
        ) / 1e6

    return Estimate(len(requests), headings, input_tokens, usd(expected), usd(worst))


def describe_estimate(found: Estimate) -> str:
    return (
        f"{found.headings:,} headings in {found.requests:,} requests, about "
        f"{found.input_tokens:,} tokens in. Estimated cost ${found.expected_usd:.2f} "
        f"(at most ${found.worst_usd:.2f})."
    )


def parse_reply(text: str) -> dict[str, str] | None:
    """The reply's JSON object, or None. A stray word or code fence around it is ignored;
    with more than one object, the last complete one wins."""
    decoder = json.JSONDecoder()
    found: dict[str, str] | None = None
    position = text.find("{")
    while position != -1:
        try:
            value, end = decoder.raw_decode(text, position)
        except json.JSONDecodeError:
            position = text.find("{", position + 1)
            continue
        if isinstance(value, dict) and all(isinstance(v, str) for v in value.values()):
            found = cast(dict[str, str], value)
        position = text.find("{", end)
    return found


@dataclass(frozen=True)
class Written:
    uri: str
    label: str
    vocabulary: str
    description: str | None
    thin: bool
    written_by: str  # "model" or "code"
    model: str | None
    prompt_version: str | None
    date: str
    context: str | None  # the fixed line from code, for LCGFT
    generated: bool = True


def context_for(vocabulary: str) -> str | None:
    return LCGFT_LINE if vocabulary == "lcgft" else None


def read_answers(
    request: Request, text: str, materials: dict[str, Material], settings: Settings, date: str
) -> tuple[list[Written], list[str]]:
    """Descriptions from one reply, and the headings to send again. An id the request
    didn't have is ignored; a missing, empty or overlong answer is sent again."""
    answers = parse_reply(text) or {}
    written: list[Written] = []
    retry: list[str] = []
    for short_id, uri in request.uris.items():
        material = materials[uri]
        answer = answers.get(short_id, "").strip()
        if not answer or len(answer) > MAX_CHARS:
            retry.append(uri)
            continue
        thin = answer.upper().strip(" .\"'") == THIN
        written.append(
            Written(
                uri,
                material.label,
                material.vocabulary,
                None if thin else answer,
                thin,
                "model",
                settings.model,
                settings.prompt,
                date,
                context_for(material.vocabulary),
            )
        )
    return written, retry


Transport = Callable[[str, str, dict[str, Any] | None], dict[str, Any]]


class Busy(Exception):
    """OpenRouter asked us to try again shortly (503 or 429)."""


def openrouter(settings: Settings) -> Transport:
    """Calls OpenRouter with the key from the environment. The key is never printed."""
    key = os.environ.get(settings.key_env)
    if not key:
        raise SystemExit(f"Set {settings.key_env} to an OpenRouter key first.")

    address = urllib.parse.urlsplit(settings.base_url)
    if address.scheme != "https" or not address.hostname:
        raise SystemExit(f"base_url must be an https address, not {settings.base_url}")

    def call(method: str, path: str, body: dict[str, Any] | None) -> dict[str, Any]:
        connection = http.client.HTTPSConnection(address.hostname or "", timeout=120)
        try:
            connection.request(
                method,
                address.path + path,
                body=None if body is None else json.dumps(body).encode("utf-8"),
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            )
            reply = connection.getresponse()
            text = reply.read().decode("utf-8", "replace")
        finally:
            connection.close()
        if reply.status in (429, 503):
            raise Busy(f"OpenRouter said {reply.status}: {text[:200]}")
        if reply.status >= 400:
            raise SystemExit(f"OpenRouter said {reply.status} to {method} {path}: {text[:500]}")
        return cast(dict[str, Any], json.loads(text or "{}"))

    return call


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as lines:
        return [json.loads(line) for line in lines if line.strip()]


def write_jsonl(path: Path, rows: Iterable[Any]) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as out:
        for row in rows:
            data = asdict(row) if is_dataclass(row) and not isinstance(row, type) else row
            out.write(json.dumps(data) + "\n")


def today() -> str:
    return datetime.now(UTC).date().isoformat()


def prepare(
    database: Path, uris: Sequence[str], work: Path, settings: Settings, log: TextIO
) -> list[Material]:
    work.mkdir(parents=True, exist_ok=True)
    materials: list[Material] = []
    skipped = 0
    with VocabDatabase(database) as vocab:
        for uri in dict.fromkeys(uris):
            found = gather(vocab, uri)
            if found is None:
                skipped += 1
            else:
                materials.append(found)
    sent = [m for m in materials if not m.thin]
    thin = [
        Written(
            m.uri,
            m.label,
            m.vocabulary,
            None,
            True,
            "code",
            None,
            None,
            today(),
            context_for(m.vocabulary),
        )
        for m in materials
        if m.thin
    ]
    write_jsonl(work / "material.jsonl", sent)
    write_jsonl(work / "thin.jsonl", thin)
    print(
        f"{len(sent):,} headings to describe, {len(thin):,} thin (never sent), "
        f"{skipped:,} skipped (not current LCSH or LCGFT).",
        file=log,
    )
    print(describe_estimate(estimate(requests_for(sent, settings), settings)), file=log)
    return sent


def load_material(work: Path) -> list[Material]:
    return [Material(**row) for row in read_jsonl(work / "material.jsonl")]


def submit(
    work: Path,
    name: str,
    settings: Settings,
    transport: Transport,
    log: TextIO,
    only: set[str] | None = None,
    group_size: int | None = None,
) -> str | None:
    """Send one batch and return its id, or None if the estimate is over the cap."""
    saved = work / f"{name}.batch.json"
    if saved.exists():
        raise SystemExit(f"{saved} already exists; choose another name.")
    materials = [m for m in load_material(work) if only is None or m.uri in only]
    requests = requests_for(materials, settings, group_size)
    found = estimate(requests, settings)
    print(describe_estimate(found), file=log)
    if found.worst_usd > settings.cap_usd:
        print(f"Stopped: the most it could cost is over the ${settings.cap_usd:.2f} cap.", file=log)
        return None
    # OpenRouter reads these fields before "requests", so they come first.
    reply = transport(
        "POST",
        "/batches",
        {
            "endpoint": "/v1/messages",
            "model": settings.model,
            "requests": [{"custom_id": r.custom_id, "body": r.body} for r in requests],
        },
    )
    saved.write_text(
        json.dumps(
            {
                "id": reply["id"],
                "submitted": datetime.now(UTC).isoformat(timespec="seconds"),
                "model": settings.model,
                "prompt_version": settings.prompt,
                "estimate": asdict(found),
                "requests": {r.custom_id: r.uris for r in requests},
            },
            indent=1,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"Sent batch {reply['id']} ({reply.get('status')}).", file=log)
    return str(reply["id"])


def _results(transport: Transport, batch_id: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    cursor: str | None = None
    while True:
        path = f"/batches/{batch_id}/results?limit=1000"
        if cursor:
            path += f"&cursor={cursor}"
        page = transport("GET", path, None)
        rows += page.get("data", [])
        cursor = page.get("next_cursor")
        if not page.get("has_more") or not cursor:
            return rows


def reply_text(row: dict[str, Any]) -> str:
    """The text of one result row's answer, or "" if it failed."""
    response = row.get("response") or {}
    if row.get("error") or response.get("status_code") != 200:
        return ""
    content = (response.get("body") or {}).get("content") or []
    return "".join(part.get("text", "") for part in content if part.get("type") == "text")


def fetch(
    work: Path, name: str, settings: Settings, transport: Transport, log: TextIO, keep: bool = False
) -> bool:
    """Save a finished batch's descriptions. False if it's still running."""
    saved = json.loads((work / f"{name}.batch.json").read_text(encoding="utf-8"))
    try:
        batch = transport("GET", f"/batches/{saved['id']}", None)
    except Busy as busy:
        print(f"Batch {saved['id']} isn't readable yet ({busy}).", file=log)
        return False
    status = batch.get("status")
    counts = batch.get("request_counts") or {}
    if status not in FINAL:
        print(f"Batch {saved['id']} is {status}: {counts}.", file=log)
        return False
    materials = {m.uri: m for m in load_material(work)}
    requests = {
        custom_id: Request(custom_id, uris, {}) for custom_id, uris in saved["requests"].items()
    }
    written: list[Written] = []
    retry: list[str] = []
    answered: set[str] = set()
    date = today()
    rows = _results(transport, saved["id"]) if status == "completed" else []
    write_jsonl(work / f"{name}.results.jsonl", rows)  # OpenRouter's raw replies, kept for checks
    for row in rows:
        request = requests.get(str(row.get("custom_id")))
        if request is None or request.custom_id in answered:
            continue
        answered.add(request.custom_id)
        done, again = read_answers(request, reply_text(row), materials, settings, date)
        written += done
        retry += again
    for custom_id, request in requests.items():
        if custom_id not in answered:
            retry += request.uris.values()
    write_jsonl(work / f"{name}.descriptions.jsonl", written)
    (work / f"{name}.retry.txt").write_text(
        "".join(f"{uri}\n" for uri in retry), encoding="utf-8", newline="\n"
    )
    usage = batch.get("usage") or {}
    submitted = datetime.fromisoformat(saved["submitted"])
    finished = batch.get("finalized_at")
    minutes = (
        round((datetime.fromtimestamp(finished, UTC) - submitted).total_seconds() / 60, 1)
        if finished
        else None
    )
    calls = work / "calls.csv"
    new = not calls.exists()
    with calls.open("a", encoding="utf-8", newline="") as out:
        table = csv.writer(out, lineterminator="\n")
        if new:
            table.writerow(
                [
                    "name",
                    "batch",
                    "status",
                    "model",
                    "prompt_version",
                    "requests",
                    "headings",
                    "described",
                    "thin",
                    "retry",
                    "input_tokens",
                    "output_tokens",
                    "cost_usd",
                    "submitted",
                    "minutes",
                ]
            )
        table.writerow(
            [
                name,
                saved["id"],
                status,
                saved["model"],
                saved["prompt_version"],
                len(requests),
                sum(len(r.uris) for r in requests.values()),
                sum(1 for w in written if not w.thin),
                sum(1 for w in written if w.thin),
                len(retry),
                usage.get("prompt_tokens"),
                usage.get("completion_tokens"),
                usage.get("cost"),
                saved["submitted"],
                minutes,
            ]
        )
    print(
        f"Batch {status}: {sum(1 for w in written if not w.thin):,} described, "
        f"{sum(1 for w in written if w.thin):,} thin, {len(retry):,} to send again. "
        f"Cost ${usage.get('cost') or 0:.4f}.",
        file=log,
    )
    if not keep:
        transport("DELETE", f"/batches/{saved['id']}", None)
        print("Deleted the batch from OpenRouter.", file=log)
    return True


def read_uris(path: Path) -> list[str]:
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def main(argv: list[str] | None = None, transport: Transport | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write heading descriptions (ADR 0010).")
    commands = parser.add_subparsers(dest="command", required=True)
    step = commands.add_parser("prepare")
    step.add_argument("database", type=Path)
    step.add_argument("uris", type=Path)
    step.add_argument("work", type=Path)
    step = commands.add_parser("submit")
    step.add_argument("work", type=Path)
    step.add_argument("name")
    step.add_argument("--only", type=Path)
    step.add_argument("--group-size", type=int)
    step = commands.add_parser("fetch")
    step.add_argument("work", type=Path)
    step.add_argument("name")
    step.add_argument("--keep", action="store_true")
    args = parser.parse_args(argv)
    settings = load_settings()
    if args.command == "prepare":
        prepare(args.database, read_uris(args.uris), args.work, settings, sys.stdout)
        return 0
    call = transport or openrouter(settings)
    if args.command == "submit":
        only = set(read_uris(args.only)) if args.only else None
        sent = submit(args.work, args.name, settings, call, sys.stdout, only, args.group_size)
        return 0 if sent else 1
    fetch(args.work, args.name, settings, call, sys.stdout, args.keep)
    return 0


if __name__ == "__main__":
    sys.exit(main())

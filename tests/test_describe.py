"""The description script (ADR 0010), with recorded-style replies. Nothing calls OpenRouter."""

import io
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from descriptions import describe
from metablue_vocab import build
from metablue_vocab.search import VocabDatabase

FIXTURES = Path(__file__).parent / "fixtures"
POPULAR_MUSIC = "http://id.loc.gov/authorities/subjects/sh85088865"
ROCK_MUSIC = "http://id.loc.gov/authorities/subjects/sh85114675"
MAPS = "http://id.loc.gov/authorities/genreForms/gf2011026387"
LAND_USE_PLANNING = "http://id.loc.gov/authorities/subjects/sh85074348"
FAST_URI = "http://id.worldcat.org/fast/1"


@pytest.fixture(scope="module")
def database(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build.build(
        build.find_fast_files(FIXTURES),
        FIXTURES / "lcc-outline.txt",
        tmp_path_factory.mktemp("vocab") / "vocab.sqlite",
        "2026-01-01",
        log=io.StringIO(),
        lc_files=build.find_lc_files(FIXTURES),
    )


@pytest.fixture
def settings() -> describe.Settings:
    return replace(describe.load_settings(), group_size=2)


def all_lc(database: Path) -> list[str]:
    import sqlite3

    db = sqlite3.connect(database)
    try:
        rows = db.execute(
            "SELECT uri FROM headings WHERE vocabulary IN ('lcsh', 'lcgft') ORDER BY uri"
        ).fetchall()
    finally:
        db.close()
    return [row[0] for row in rows]


class FakeOpenRouter:
    """Answers like OpenRouter's batch service, from canned replies."""

    def __init__(self, status: str = "completed", texts: dict[str, str] | None = None) -> None:
        self.status = status
        self.texts = texts or {}
        self.calls: list[tuple[str, str, dict[str, Any] | None]] = []
        self.sent: dict[str, Any] = {}

    def __call__(self, method: str, path: str, body: dict[str, Any] | None) -> dict[str, Any]:
        self.calls.append((method, path, body))
        if method == "POST":
            self.sent = body or {}
            return {"id": "batch_1", "status": "validating"}
        if method == "DELETE":
            return {"id": "batch_1", "deletion": {"openrouter": "deleted"}}
        if "/results" in path:
            rows = [
                {
                    "custom_id": custom_id,
                    "response": {
                        "status_code": 200,
                        "body": {"content": [{"type": "text", "text": text}]},
                    },
                    "error": None,
                }
                for custom_id, text in self.texts.items()
            ]
            rows.append({"custom_id": "g99999", "response": None, "error": {"message": "x"}})
            if "cursor=" not in path:
                return {"data": rows[:1], "has_more": True, "next_cursor": "page2"}
            return {"data": rows[1:], "has_more": False, "next_cursor": None}
        return {
            "id": "batch_1",
            "status": self.status,
            "request_counts": {"total": 2, "completed": 1, "failed": 0},
            "finalized_at": 1893456000 if self.status == "completed" else None,
            "usage": {"prompt_tokens": 1200, "completion_tokens": 300, "cost": 0.000135},
        }


def test_gather_reads_lc_material(database: Path) -> None:
    with VocabDatabase(database) as vocab:
        music = describe.gather(vocab, POPULAR_MUSIC)
        maps = describe.gather(vocab, MAPS)
        planning = describe.gather(vocab, LAND_USE_PLANNING)
        assert describe.gather(vocab, FAST_URI) is None
        assert describe.gather(vocab, "http://example.org/none") is None
    assert music is not None and maps is not None and planning is not None
    assert music.lines[0] == "Kind: LCSH topic"
    assert any(line.startswith("Scope note: Here are entered popular") for line in music.lines)
    assert any(line.startswith("Also called: ") and "Pop music" in line for line in music.lines)
    assert "Narrower (some): Rock music" in music.lines
    assert all(not line.endswith(": ") for line in music.lines)  # empty links are left out
    assert not music.thin
    assert maps.lines[0] == "Kind: LCGFT genre/form"
    assert any(line.startswith("Parts: Land use; Planning") for line in planning.lines)
    assert describe.kind_name("lcsh", "topical", "subdivision").endswith("another heading)")
    assert describe.kind_name("lcsh", "temporal", "simple") == "LCSH temporal"


class BareVocab:
    """A heading with nothing to go on: no notes, other wordings or links."""

    def heading(self, uri: str) -> dict[str, object] | None:
        return {
            "status": "current",
            "vocabulary": "lcsh",
            "category": "geographic",
            "form": "simple",
            "label": "Smith Creek (Or.)",
            "notes": [{"marc_tag": "667", "text": "Internal note"}],
            "variants": [{"kind": "earlier_form", "label": "Smith Cr."}],
            "relations": [
                {"kind": "broader", "target_label": ""},
                {"kind": "broader", "target_label": "Rivers--Oregon"},
            ],
            "narrower": [],
        }


def test_thin_means_nothing_beyond_the_kind(database: Path) -> None:
    bare = describe.gather(BareVocab(), "http://id.loc.gov/authorities/subjects/sh0")
    assert bare is not None and bare.thin
    assert bare.lines == ["Kind: LCSH place", "Broader: Rivers--Oregon"]
    with VocabDatabase(database) as vocab:
        found = [describe.gather(vocab, uri) for uri in all_lc(database)]
    materials = [m for m in found if m is not None]
    assert materials and all(
        m.thin == all(line.startswith("Broader: ") for line in m.lines[1:]) for m in materials
    )


def test_requests_group_headings_and_fence_the_material(
    database: Path, settings: describe.Settings
) -> None:
    with VocabDatabase(database) as vocab:
        materials = [describe.gather(vocab, uri) for uri in (POPULAR_MUSIC, ROCK_MUSIC, MAPS)]
    requests = describe.requests_for([m for m in materials if m], settings)
    assert [r.custom_id for r in requests] == ["g00001", "g00002"]
    assert requests[0].uris == {"h1": POPULAR_MUSIC, "h2": ROCK_MUSIC}
    assert requests[1].uris == {"h1": MAPS}
    body = requests[0].body
    assert body["max_tokens"] == 2 * settings.max_tokens_per_heading + 100
    assert body["thinking"] == {"type": "disabled"}
    assert body["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert body["system"][0]["text"].startswith("You write short, plain-language")
    content = body["messages"][0]["content"]
    assert content.startswith("<lc_material>\n[h1] Popular music\nKind: LCSH topic")
    assert "</lc_material>" in content and content.endswith("2 ids: h1, h2.")
    assert len(describe.requests_for([m for m in materials if m], settings, group_size=1)) == 3


def test_estimate(database: Path, settings: describe.Settings) -> None:
    with VocabDatabase(database) as vocab:
        music = describe.gather(vocab, POPULAR_MUSIC)
    assert music is not None
    found = describe.estimate(describe.requests_for([music], settings), settings)
    assert found.requests == 1 and found.headings == 1
    assert 0 < found.expected_usd < found.worst_usd < 0.001
    assert describe.describe_estimate(found).startswith("1 headings in 1 requests")


def test_parse_reply() -> None:
    assert describe.parse_reply('{"h1": "A"}') == {"h1": "A"}
    assert describe.parse_reply('```json\n{"h1": "A"}\n```') == {"h1": "A"}
    assert describe.parse_reply('{"h1": "A"} then {"h1": "B", "h2": "C"}') == {
        "h1": "B",
        "h2": "C",
    }
    assert describe.parse_reply('{"h1": {"nested": 1}}') is None
    assert describe.parse_reply("no json {here") is None


def test_read_answers_checks_every_id(database: Path, settings: describe.Settings) -> None:
    with VocabDatabase(database) as vocab:
        found = [describe.gather(vocab, uri) for uri in (POPULAR_MUSIC, ROCK_MUSIC, MAPS)]
    materials = {m.uri: m for m in found if m}
    request = describe.Request("g1", {"h1": POPULAR_MUSIC, "h2": ROCK_MUSIC, "h3": MAPS}, {})
    reply = json.dumps({"h1": "Music of wide appeal.", "h3": "thin.", "h9": "Made up."})
    written, retry = describe.read_answers(request, reply, materials, settings, "2026-12-12")
    assert retry == [ROCK_MUSIC]
    assert [(w.uri, w.description, w.thin) for w in written] == [
        (POPULAR_MUSIC, "Music of wide appeal.", False),
        (MAPS, None, True),
    ]
    assert written[0].model == settings.model and written[0].prompt_version == settings.prompt
    assert written[0].generated and written[0].written_by == "model"
    assert written[0].context is None and written[1].context == describe.LCGFT_LINE
    too_long = json.dumps({"h1": "x" * (describe.MAX_CHARS + 1)})
    assert describe.read_answers(request, too_long, materials, settings, "d")[1] == [
        POPULAR_MUSIC,
        ROCK_MUSIC,
        MAPS,
    ]


def prepared(database: Path, tmp_path: Path, settings: describe.Settings) -> Path:
    work = tmp_path / "work"
    log = io.StringIO()
    describe.prepare(database, [*all_lc(database), FAST_URI], work, settings, log)
    assert "thin (never sent)" in log.getvalue() and " skipped (not current" in log.getvalue()
    return work


def test_prepare_sets_thin_headings_aside(
    database: Path, tmp_path: Path, settings: describe.Settings
) -> None:
    work = prepared(database, tmp_path, settings)
    sent = describe.load_material(work)
    thin = describe.read_jsonl(work / "thin.jsonl")
    assert sent and not any(m.thin for m in sent)
    assert all(row["thin"] and row["written_by"] == "code" for row in thin)
    assert {m.uri for m in sent}.isdisjoint(row["uri"] for row in thin)


def test_submit_and_fetch(database: Path, tmp_path: Path, settings: describe.Settings) -> None:
    work = prepared(database, tmp_path, settings)
    only = {POPULAR_MUSIC, ROCK_MUSIC, MAPS}
    fake = FakeOpenRouter(
        texts={
            "g00001": json.dumps({"h1": "Pop and other music of wide appeal.", "h2": "THIN"}),
        }
    )
    log = io.StringIO()
    assert describe.submit(work, "s1", settings, fake, log, only=only) == "batch_1"
    assert list(fake.sent)[:2] == ["endpoint", "model"]
    assert fake.sent["endpoint"] == "/v1/messages" and len(fake.sent["requests"]) == 2
    saved = json.loads((work / "s1.batch.json").read_text(encoding="utf-8"))
    assert saved["id"] == "batch_1" and set(saved["requests"]) == {"g00001", "g00002"}
    with pytest.raises(SystemExit):
        describe.submit(work, "s1", settings, fake, log, only=only)

    fake.status = "in_progress"
    assert not describe.fetch(work, "s1", settings, fake, log)
    fake.status = "completed"
    assert describe.fetch(work, "s1", settings, fake, log)
    written = describe.read_jsonl(work / "s1.descriptions.jsonl")
    assert len(describe.read_jsonl(work / "s1.results.jsonl")) == 2
    order = list(saved["requests"]["g00001"].values())
    assert [(w["uri"], w["thin"]) for w in written] == [(order[0], False), (order[1], True)]
    retry = (work / "s1.retry.txt").read_text(encoding="utf-8").split()
    assert retry == list(saved["requests"]["g00002"].values())
    calls = (work / "calls.csv").read_text(encoding="utf-8").splitlines()
    assert calls[0].startswith("name,batch,status,model")
    assert calls[1].startswith("s1,batch_1,completed,anthropic/")
    assert ",1200,300,0.000135," in calls[1]
    assert fake.calls[-1] == ("DELETE", "/batches/batch_1", None)
    assert "Deleted the batch" in log.getvalue()

    calls_before = len(fake.calls)
    assert describe.fetch(work, "s1", settings, fake, io.StringIO(), keep=True)
    assert all(method != "DELETE" for method, _, _ in fake.calls[calls_before:])


def test_submit_stops_over_the_cap(
    database: Path, tmp_path: Path, settings: describe.Settings
) -> None:
    work = prepared(database, tmp_path, settings)
    fake = FakeOpenRouter()
    log = io.StringIO()
    assert describe.submit(work, "s2", replace(settings, cap_usd=0.0), fake, log) is None
    assert fake.calls == [] and "Stopped" in log.getvalue()
    assert not (work / "s2.batch.json").exists()


def test_failed_batch_sends_everything_again(
    database: Path, tmp_path: Path, settings: describe.Settings
) -> None:
    work = prepared(database, tmp_path, settings)
    fake = FakeOpenRouter()
    describe.submit(work, "s3", settings, fake, io.StringIO(), only={POPULAR_MUSIC})
    fake.status = "failed"
    assert describe.fetch(work, "s3", settings, fake, io.StringIO())
    assert (work / "s3.retry.txt").read_text(encoding="utf-8").split() == [POPULAR_MUSIC]
    assert describe.read_jsonl(work / "s3.descriptions.jsonl") == []


def test_reply_text() -> None:
    ok = {"response": {"status_code": 200, "body": {"content": [{"type": "text", "text": "A"}]}}}
    assert describe.reply_text(ok) == "A"
    assert describe.reply_text({"response": {"status_code": 500}}) == ""
    assert describe.reply_text({"response": None, "error": {"message": "x"}}) == ""


def test_openrouter_needs_a_key_and_https(
    monkeypatch: pytest.MonkeyPatch, settings: describe.Settings
) -> None:
    monkeypatch.delenv(settings.key_env, raising=False)
    with pytest.raises(SystemExit, match="Set OPENROUTER_API_KEY"):
        describe.openrouter(settings)
    monkeypatch.setenv(settings.key_env, "test-key")
    with pytest.raises(SystemExit, match="https"):
        describe.openrouter(replace(settings, base_url="http://openrouter.ai/api/v1"))


class FakeConnection:
    sent: list[tuple[str, str, bytes | None, dict[str, str]]] = []
    status = 200
    text = '{"id": "batch_1"}'

    def __init__(self, host: str, timeout: int) -> None:
        assert host == "openrouter.ai"

    def request(self, method: str, url: str, body: bytes | None, headers: dict[str, str]) -> None:
        FakeConnection.sent.append((method, url, body, headers))

    def getresponse(self) -> "FakeConnection":
        return self

    def read(self) -> bytes:
        return self.text.encode("utf-8")

    def close(self) -> None:
        pass


def test_openrouter_calls(monkeypatch: pytest.MonkeyPatch, settings: describe.Settings) -> None:
    monkeypatch.setenv(settings.key_env, "test-key")
    monkeypatch.setattr("http.client.HTTPSConnection", FakeConnection)
    call = describe.openrouter(settings)
    assert call("POST", "/batches", {"a": 1}) == {"id": "batch_1"}
    method, url, body, headers = FakeConnection.sent[-1]
    assert (method, url, body) == ("POST", "/api/v1/batches", b'{"a": 1}')
    assert headers["Authorization"] == "Bearer test-key"
    FakeConnection.status, FakeConnection.text = 402, "not enough credit"
    with pytest.raises(SystemExit, match="402"):
        call("GET", "/batches/x", None)
    FakeConnection.status, FakeConnection.text = 503, "not readable yet"
    with pytest.raises(describe.Busy):
        call("GET", "/batches/x", None)
    FakeConnection.status, FakeConnection.text = 200, '{"id": "batch_1"}'


def test_fetch_waits_while_openrouter_is_busy(
    database: Path, tmp_path: Path, settings: describe.Settings
) -> None:
    work = prepared(database, tmp_path, settings)
    fake = FakeOpenRouter()
    describe.submit(work, "s4", settings, fake, io.StringIO(), only={POPULAR_MUSIC})

    def busy(method: str, path: str, body: dict[str, Any] | None) -> dict[str, Any]:
        raise describe.Busy("OpenRouter said 503: not readable yet")

    log = io.StringIO()
    assert not describe.fetch(work, "s4", settings, busy, log)
    assert "isn't readable yet" in log.getvalue()


def test_command_line(database: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    uris = tmp_path / "uris.txt"
    uris.write_text(f"{POPULAR_MUSIC}\n\n{MAPS}\n", encoding="utf-8")
    work = tmp_path / "cli"
    assert describe.main(["prepare", str(database), str(uris), str(work)]) == 0
    assert "2 headings to describe" in capsys.readouterr().out
    fake = FakeOpenRouter(texts={"g00001": json.dumps({"h1": "A.", "h2": "B."})})
    assert describe.main(["submit", str(work), "c1", "--only", str(uris)], fake) == 0
    assert describe.main(["fetch", str(work), "c1", "--keep"], fake) == 0
    assert len(describe.read_jsonl(work / "c1.descriptions.jsonl")) == 2


def test_a_recorded_reply(settings: describe.Settings) -> None:
    """A real reply from OpenRouter's batch service reads cleanly: every id answered once."""
    recorded = json.loads((FIXTURES / "describe-recorded-reply.json").read_text(encoding="utf-8"))
    request = describe.Request(recorded["request"]["custom_id"], recorded["request"]["uris"], {})
    materials = {
        uri: describe.Material(
            uri, label, recorded["request"]["vocabularies"][uri], "", "", [], False
        )
        for uri, label in recorded["request"]["labels"].items()
    }
    text = describe.reply_text(recorded["row"])
    written, retry = describe.read_answers(request, text, materials, settings, "2026-12-12")
    assert retry == []
    assert len(written) == len(request.uris)
    assert all(w.description or w.thin for w in written)
    assert all(len(w.description or "") <= describe.MAX_CHARS for w in written)

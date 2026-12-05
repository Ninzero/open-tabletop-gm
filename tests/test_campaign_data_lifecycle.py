"""Exercise legacy saves, durable character identity, and resumed module imports."""
import codecs
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import import_campaign as importer
import name_registry as registry
import paths


@pytest.fixture
def game_home(tmp_path, monkeypatch):
    for key in list(os.environ):
        if key.startswith(("AGY_", "GM_", "PLUGIN_", "CLAUDE_PLUGIN_")):
            monkeypatch.delenv(key)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    return tmp_path


def play(script, *args, check=True):
    return subprocess.run([sys.executable, "-B", str(ROOT / "scripts/gm.py"),
                           f"scripts/{script}.py", *map(str, args)], capture_output=True,
                          encoding="utf-8", check=check, timeout=30)


def picker(*args):
    return json.loads(play("scenarios", *args).stdout)


def test_generated_scenario_starts_independent_campaigns(game_home):
    title = paths.filesystem_name("雾港")
    opening = Path(paths.filesystem_name(picker("new", title)["opening"]))
    assert picker("list") == []
    assert play("scenarios", "load", title, check=False).returncode != 0
    state = opening / "state.md"
    state.write_text("# Campaign: Fog Harbor\n**System Module:** brp\nThe gate is closed.", encoding="utf-8")
    sheet = opening / "characters/Scout.md"
    sheet.write_text("# Scout\nHP 8", encoding="utf-8")
    assert picker("new", title)["opening"] == paths.path_text(opening)
    picker("publish", title)
    opening = paths.scenario_dir(title)
    state = opening / "state.md"
    sheet = opening / "characters/Scout.md"
    assert play("scenarios", "new", title, check=False).returncode != 0
    assert [e["kind"] for e in picker("list")] == ["scenario"]
    assert not paths.campaigns_dir().exists()

    first = picker("load", title)
    assert (first["name"], first["status"]) == ("雾港", "started")
    run = paths.find_campaign(title)
    (run / "state.md").write_text("The party opened the gate.", encoding="utf-8")
    (run / "characters/Scout.md").write_text("# Scout\nHP 4", encoding="utf-8")
    (run / "session-log.md").write_text("Session 1: gate opened", encoding="utf-8")
    result = picker("load", title)
    assert result["status"] == "choose"
    assert {e["kind"] for e in result["choices"]} == {"campaign", "scenario"}
    assert paths.list_campaigns() == [run]
    resumed = picker("load", title, "--kind", "campaign")
    assert resumed["status"] == "resumed" and resumed["scenario"] == "雾港"
    assert play("scenarios", "load", title, "--as", title, check=False).returncode != 0
    assert (run / "state.md").read_text(encoding="utf-8") == "The party opened the gate."

    with ThreadPoolExecutor(max_workers=2) as workers:
        tables = list(workers.map(lambda _: picker("load", title, "--kind", "scenario"), range(2)))
    assert {e["name"] for e in tables} == {"雾港-2", "雾港-3"}
    for table in tables:
        campaign = Path(paths.filesystem_name(table["path"]))
        assert (campaign / "characters/Scout.md").read_bytes() == sheet.read_bytes()
        assert (campaign / "state.md").read_bytes() == state.read_bytes()
        assert (campaign / "session-log.md").read_bytes() == (opening / "session-log.md").read_bytes()
    assert "closed" in state.read_text(encoding="utf-8")
    assert sheet.read_text(encoding="utf-8") == "# Scout\nHP 8"
    assert not (opening / "scenario.json").exists()


def test_copying_a_played_campaign_into_the_library_round_trips_every_file(game_home):
    def contents(root):
        return {p.relative_to(root): p.read_bytes() if p.is_file() else None for p in root.rglob("*")}

    original = paths.find_campaign("Friday")
    original.mkdir(parents=True)
    (original / "state.md").write_bytes(b"# Campaign: Friday\r\n**Session count:** 3\r\nChapter 2")
    (original / "session-log.md").write_text("第三场：港门已经打开。", encoding="utf-8")
    (original / "characters").mkdir()
    (original / "characters/scout.md").write_text("HP 4/8", encoding="utf-8")
    (original / "handouts").mkdir()
    (original / "handouts/map.png").write_bytes(b"\x89PNG\x00\xff")
    (original / "unused room").mkdir()
    # An ordinary save can already contain files with names used by the old wrapper.
    (original / "opening").mkdir()
    (original / "opening/state.md").write_text("Unrelated handout", encoding="utf-8")
    paths.write_json(original / "scenario.json", {"status": "draft", "origin": "import"})
    paths.write_json(original / ".scenario-origin.json", {"scenario": "Original adventure"})

    template = paths.scenario_dir("After the gate")
    shutil.copytree(original, template)
    saved = contents(original)
    assert [(item["kind"], item["name"]) for item in picker("list")] == [
        ("campaign", "Friday"), ("scenario", "After the gate")]
    assert play("scenarios", "new", template.name, check=False).returncode != 0
    for name in ("Saturday", "Sunday"):
        table = picker("load", template.name, "--as", name)
        assert table["name"] == name and table["scenario"] == template.name
        copy = Path(table["path"])
        assert contents(copy) == saved
        (copy / "session-log.md").write_text("Chapter 3", encoding="utf-8")
        assert picker("load", name)["scenario"] == template.name
    assert contents(original) == contents(template) == saved


def test_old_wrapper_is_readable_and_unpublished_drafts_stay_hidden(game_home):
    wrapper = paths.scenario_dir("Old harbor")
    opening = wrapper / "opening"
    opening.mkdir(parents=True)
    (opening / "state.md").write_text("Harbor before dawn", encoding="utf-8")
    paths.write_json(wrapper / "scenario.json", {"origin": "new", "status": "draft"})
    assert picker("list") == []
    assert picker("new", wrapper.name)["opening"] == str(opening)
    picker("publish", wrapper.name)
    table = Path(picker("load", wrapper.name)["path"])
    assert (table / "state.md").read_bytes() == (opening / "state.md").read_bytes()
    assert list(table.iterdir()) == [table / "state.md"]


def test_imported_scenario_publishes_after_validation_and_survives_source_removal(game_home):
    book = game_home / "tides.txt"
    book.write_text("The tide is low.", encoding="utf-8")
    base = (book, "--scenario", "tides")
    old_save = paths.find_campaign("tides") / "state.md"
    old_save.parent.mkdir(parents=True)
    old_save.write_text("An older table", encoding="utf-8")
    assert json.loads(play("import_campaign", *base, "--progress").stdout)["status"] == "new"
    draft = json.loads(play("import_campaign", *base, "--prepare", "--model", "inherit").stdout)
    opening = Path(draft["opening"])
    assert not (old_save.parent / ".import-progress.sqlite3").exists()
    assert play("scenarios", "publish", "tides", check=False).returncode != 0
    assert play("import_campaign", *base, "--publish", check=False).returncode != 0
    assert [e["kind"] for e in picker("list")] == ["campaign"]
    chunk = play("import_campaign", *base, "--chunk", "0").stdout
    (opening / "source").mkdir()
    (opening / "source/1.1.md").write_text(chunk, encoding="utf-8")
    play("import_campaign", *base, "--complete", "0", "--chapter", "1.1")
    assert json.loads(play("import_campaign", *base, "--progress").stdout)["pending"] == []
    (opening / "arc.md").write_text('- id: "1.1"', encoding="utf-8")
    (opening / "source-index.draft.md").write_text("source/1.1.md", encoding="utf-8")
    for _ in range(2):
        published = json.loads(play("import_campaign", *base, "--publish").stdout)
        assert published["status"] == "published"
    opening = paths.scenario_dir("tides")
    assert Path(published["opening"]) == opening
    assert json.loads(play("import_campaign", *base, "--progress").stdout)["status"] == "published"
    assert play("corpus_check", "--scenario", "tides").returncode == 0
    book.unlink()
    for name in ("Friday", "Sunday"):
        result = picker("load", "tides", "--as", name)
        camp = Path(result["path"])
        assert result["name"] == name and result["scenario"] == "tides"
        assert not (camp / ".import-progress.sqlite3").exists()
        assert (camp / "source/1.1.md").read_text(encoding="utf-8") == chunk
        assert play("corpus_check", "--campaign", name).returncode == 0
        (camp / "source/1.1.md").write_text(name, encoding="utf-8")
    assert (opening / "source/1.1.md").read_text(encoding="utf-8") == chunk
    assert old_save.read_text(encoding="utf-8") == "An older table"


def test_failed_copy_preserves_the_scenario_and_allows_retry(game_home, monkeypatch):
    import scenarios

    picker("new", "Tides")
    picker("publish", "Tides")
    opening = paths.scenario_dir("Tides")
    initial = (opening / "state.md").read_bytes()

    def interrupt_copy(source, destination, **kwargs):
        destination.mkdir()
        (destination / "state.md").write_bytes(initial)
        raise OSError("interrupted")

    with monkeypatch.context() as m:
        m.setattr(scenarios.shutil, "copytree", interrupt_copy)
        with pytest.raises(OSError, match="interrupted"):
            scenarios.load("Tides")
    assert paths.list_campaigns() == []
    assert (opening / "state.md").read_bytes() == initial
    assert picker("load", "Tides")["name"] == "Tides"


def test_load_disambiguates_data_roots_and_scopes_the_copy(game_home, monkeypatch):
    roots = [game_home / "agy-tabletop-gm", game_home / "open-tabletop-gm"]
    for root in roots:
        monkeypatch.setenv("AGY_GM_DATA_OVERRIDE", str(root))
        picker("new", "same")
        picker("publish", "same")
    monkeypatch.delenv("AGY_GM_DATA_OVERRIDE")
    result = picker("load", "same")
    assert result["status"] == "choose"
    assert {Path(e["data_root"]) for e in result["choices"]} == set(roots)
    assert all(not (root / "campaigns").exists() for root in roots)
    monkeypatch.setenv("AGY_GM_DATA_OVERRIDE", str(roots[1]))
    assert Path(picker("load", "same")["path"]) == roots[1] / "campaigns/same"
    monkeypatch.delenv("AGY_GM_DATA_OVERRIDE")

    project = game_home / "local table"
    marker = project / ".agents/agy-gm-project.json"
    marker.parent.mkdir(parents=True)
    paths.write_json(marker, {"data_root": "my saves"})
    monkeypatch.setenv("AGY_GM_WORKSPACE", str(project))
    assert picker("list") == []
    picker("new", "same")
    picker("publish", "same")
    assert Path(picker("load", "same")["path"]) == project / "my saves/campaigns/same"


def test_legacy_registry_is_scoped_and_merges_once(game_home, monkeypatch):
    monkeypatch.setenv("AGY_GM_CAMPAIGN_ROOT", str(game_home / "open-tabletop-gm"))
    registry.add("林夏", "pc", "old", 2, ["小林"])
    registry.add("Retired", "npc", "old", 1)
    registry.retire("Retired", "old")
    legacy = paths._root() / ".name_registry.json"
    # The pre-profile schema kept aliases on the identity, including retired identities.
    old = paths.read_json(legacy)
    for entry in old["entries"].values():
        entry.pop("campaigns")
    old["entries"]["retired"]["aliases"] = ["Harbor Warden"]
    paths.write_json(legacy, old)
    original = legacy.read_bytes()
    paths.write_json(legacy.with_name(".name_registry_config.json"), {"severity": "strict"})
    monkeypatch.setenv("AGY_GM_CAMPAIGN_ROOT", str(game_home / "agy-tabletop-gm"))
    registry.add("林夏", "npc", "new", 3, ["新客"])
    monkeypatch.delenv("AGY_GM_CAMPAIGN_ROOT")
    assert registry.check("林夏")["severity"] == "strict"
    for _ in range(2):
        registry.rebuild()
        assert registry.lookup("林夏", "old")["aliases"] == ["小林"]
        assert registry.lookup("林夏", "new")["aliases"] == ["新客"]
        assert len(registry.lookup("Retired")["retired_from"]) == 1
        assert registry.lookup("Retired")["campaigns"]["old"]["aliases"] == ["Harbor Warden"]
        assert not registry.lookup("Retired", "old")
    assert legacy.read_bytes() == original
    project = game_home / "local table"
    marker = project / ".agents/agy-gm-project.json"
    marker.parent.mkdir(parents=True)
    paths.write_json(marker, {"data_root": "data"})
    monkeypatch.setenv("AGY_GM_WORKSPACE", str(project))
    assert registry.lookup("林夏") is None
    assert registry.check("林夏")["severity"] == "warn"


def test_create_rename_and_retire_character_from_installed_entry(game_home):
    camp = paths.find_campaign("harbour")
    sheets = camp / "characters"
    sheets.mkdir(parents=True)
    (camp / "state.md").write_text("# Harbour", encoding="utf-8")
    sheet = sheets / "sheet one.md"
    sheet.write_text("# Mira Voss\nMira Voss keeps the map.", encoding="utf-8")
    play("name_registry", "sync", "--campaign", "harbour")
    registry.add("Mira Voss", "pc", "harbour", 2, ["Navigator"])
    play("npc_rename", "--campaign", "harbour", "--type", "pc", "--old", "Mira Voss",
         "--new", "Mira Vale", "--yes")
    target = sheets / "mira_vale.md"
    assert target.read_bytes() == registry.roster_file("Mira Vale").read_bytes()
    assert "Mira Voss" not in target.read_text(encoding="utf-8")
    assert registry.lookup("Mira Vale", "harbour")["aliases"] == ["Navigator"]
    assert not registry.lookup("Mira Voss", "harbour")
    assert not registry.roster_file("Mira Voss").exists()
    play("name_registry", "retire", "--campaign", "harbour", "--name", "Mira Vale")
    play("name_registry", "sync", "--campaign", "harbour")
    registry.rebuild()
    assert not registry.lookup("Mira Vale", "harbour")
    assert not target.exists()
    assert not registry.roster_file("Mira Vale").exists()
    assert (sheets / "retired" / "mira_vale.md").is_file()
    assert registry.lookup("Mira Voss")["retired_from"][0]["replaced_by"] == "mira_vale"


def test_book_index_survives_resume_and_detects_byte_changes(game_home, monkeypatch):
    book = game_home / "book.md"
    text = ("潮汐到来的那天。\n" * 2200) + "终章\n"
    book.write_bytes(text.encode("gb18030"))
    base = [str(book), "-c", "sea"]
    args = importer.parse_args([*base, "--prepare", "--model", "inherit"])
    with pytest.raises(ValueError, match="--encoding"):
        with importer.source_index(args):
            pass
    ledger = paths.find_campaign("sea") / ".import-progress.sqlite3"
    assert not ledger.exists()
    args.encoding = "gb18030"
    with importer.source_index(args) as (db, meta):
        progress = importer.import_step(args, meta, db)
        assert progress["total_chunks"] > 1
        assert "".join(r[0] for r in db.execute("SELECT body FROM parts ORDER BY n")) == text
    # Even a PDF extractor or slow filesystem must not be touched on subsequent steps.
    with monkeypatch.context() as m:
        m.setattr(importer, "read_source", lambda *a: pytest.fail("source was re-extracted"))
        m.setattr(importer, "split_chunks", lambda *a: pytest.fail("source was re-split"))
        chunk = importer.parse_args([*base, "--chunk", "1"])
        with importer.source_index(chunk) as (db, cached):
            importer.import_step(chunk, cached, db, delivered=True)
    with closing(sqlite3.connect(ledger)) as db:
        assert db.execute("SELECT raw_sha, encoding FROM source").fetchone() == (
            hashlib.sha256(book.read_bytes()).hexdigest(), "gb18030")
    book.write_bytes(text.replace("\n", "\r\n").encode("gb18030"))
    assert "source has changed" in play("import_campaign", *base, "--progress", check=False).stderr


def test_unicode_boms_and_preupgrade_import_receipts(game_home):
    book = game_home / "book.txt"
    text = "艾琳的冒险。\n"
    for bom, codec in ((codecs.BOM_UTF16_LE, "utf-16-le"), (codecs.BOM_UTF32_BE, "utf-32-be"),
                       (codecs.BOM_UTF8, "utf-8")):
        book.write_bytes(bom + text.encode(codec))
        assert importer.extract(book) == text
    camp = paths.find_campaign("old")
    camp.mkdir(parents=True)
    ledger = camp / ".import-progress.sqlite3"
    with closing(sqlite3.connect(ledger)) as db:
        db.executescript("CREATE TABLE source(sha TEXT PRIMARY KEY, model TEXT, published INTEGER DEFAULT 0);"
                         "CREATE TABLE reads(n INTEGER PRIMARY KEY, sha TEXT);"
                         "CREATE TABLE chunks(n INTEGER PRIMARY KEY, chapters TEXT);")
        db.execute("INSERT INTO source(sha,model) VALUES (?,?)", (hashlib.sha256(text.encode()).hexdigest(), "neon"))
        db.commit()
    output = play("import_campaign", book, "-c", "old", "--chunk", "0", "--model", "neon")
    assert output.stdout == text
    assert json.loads(play("import_campaign", book, "-c", "old", "--progress").stdout)["model"] == "neon"


def test_chinese_save_extracts_the_latest_factual_relationship(game_home):
    camp = paths.find_campaign("harbour")
    (camp / "characters").mkdir(parents=True)
    (camp / "characters/pc.md").write_text("# 艾琳", encoding="utf-8")
    (camp / "npcs-full.md").write_text("## 洛安\n### Personality\n### Relationships\n### 备注\n", encoding="utf-8")
    (camp / "session-log.md").write_text("## 第十场\n洛安背叛了艾琳。\n## 第十一场\n"
                                         "天亮了。洛安被艾琳背叛了。如果洛安背叛了艾琳，怎么办？", encoding="utf-8")
    (camp / "state.md").write_text("# Harbour", encoding="utf-8")
    assert set(registry.campaign_npc_names(camp)) == {"洛安"}
    # Invoke the same graph CLI used after the save preflight, with the test runtime's PyYAML.
    cmd = [sys.executable, "-B", str(ROOT / "scripts/gm_graph.py"), "extract",
           "--campaign", "harbour", "--last-session-only", "--deterministic"]
    proposal, = json.loads(subprocess.check_output(cmd, encoding="utf-8"))
    assert (proposal["from"], proposal["type"], proposal["to"], proposal["since_session"]) == (
        "艾琳", "betrayed", "洛安", 11)
    assert proposal["source"]["anchor"] == "洛安被艾琳背叛了。"
    for _ in range(2):
        subprocess.run(cmd + ["--apply"], check=True, capture_output=True)
    graph = paths.read_json(camp / "graph.json")
    assert len(graph["edges"]) == 1
    nodes = {n["id"]: n["name"] for n in graph["nodes"]}
    assert [nodes[graph["edges"][0][key]] for key in ("from", "to")] == ["艾琳", "洛安"]


def test_project_can_copy_its_legacy_external_root(game_home, monkeypatch):
    external = game_home / "old saves"
    archived = external / "campaigns/sea/state.md"
    archived.parent.mkdir(parents=True)
    archived.write_text("old state", encoding="utf-8")
    opening = external / "scenarios/sea/opening/world.md"
    opening.parent.mkdir(parents=True)
    opening.write_text("The sea is calm", encoding="utf-8")
    project = game_home / "project"
    marker = project / ".agents/agy-gm-project.json"
    marker.parent.mkdir(parents=True)
    paths.write_json(marker, {"data_root": str(external), "mode": "plugin"})
    monkeypatch.setenv("AGY_GM_WORKSPACE", str(project))
    assert play("paths", "data-root", check=False).returncode != 0
    play("path_config", "migrate", "local saves")
    copied = paths.find_campaign("sea") / "state.md"
    assert copied.read_bytes() == archived.read_bytes()
    assert (paths.scenario_dir("sea") / "opening/world.md").read_bytes() == opening.read_bytes()
    assert paths.read_json(marker)["data_root"] == "local saves"
    assert play("path_config", "migrate", "local saves").returncode == 0
    assert play("path_config", "set", "../other", check=False).returncode != 0
    monkeypatch.setenv("AGY_GM_DATA_OVERRIDE", str(external))
    assert play("paths", "data-root", check=False).returncode != 0


def test_nested_save_and_runtime_links_stay_inside_the_project(game_home, monkeypatch):
    project = game_home / "table"
    marker = project / ".agents/agy-gm-project.json"
    marker.parent.mkdir(parents=True)
    paths.write_json(marker, {"data_root": "data"})
    monkeypatch.setenv("AGY_GM_WORKSPACE", str(project))
    camp = paths.find_campaign("harbour")
    sheets = camp / "characters"
    sheets.mkdir(parents=True)
    foreign_file = game_home / "another table.md"
    foreign_file.write_text("# Elsewhere", encoding="utf-8")
    link = sheets / "pc.md"
    try:
        link.symlink_to(foreign_file)
    except OSError as exc:
        pytest.skip(f"symlinks unavailable on this runner: {exc}")
    assert "link leaves" in play("name_registry", "sync", "--campaign", "harbour", check=False).stderr
    assert foreign_file.read_text(encoding="utf-8") == "# Elsewhere"
    runtime = project / "data/.runtime"
    runtime.mkdir()
    (runtime / "sessions").symlink_to(game_home, target_is_directory=True)
    assert play("paths", "runtime-dir", check=False).returncode != 0


def test_interrupted_rename_restores_sheets_roster_and_registry(game_home, monkeypatch):
    import npc_rename

    camp = paths.find_campaign("sea")
    sheet = camp / "characters/one.md"
    sheet.parent.mkdir(parents=True)
    original = b"# Mary\nMary owns the boat.\n"
    sheet.write_bytes(original)
    ally = camp / "characters/two.md"
    ally.write_bytes(b"# Anne\nAnne helps Mary.\n")
    (camp / "state.md").write_text("Mary", encoding="utf-8")
    registry.sync("sea")

    def fail(*args):
        raise OSError("simulated interruption before registry commit")

    monkeypatch.setattr(npc_rename, "record_rename", fail)
    monkeypatch.setattr(sys, "argv", ["rename", "--type", "pc", "--campaign", "sea", "--old", "Mary",
                                     "--new", "Wren", "--yes"])
    with pytest.raises(OSError, match="interruption"):
        npc_rename.main()
    assert sheet.read_bytes() == registry.roster_file("Mary").read_bytes() == original
    assert ally.read_bytes() == registry.roster_file("Anne").read_bytes() == b"# Anne\nAnne helps Mary.\n"
    assert not (sheet.parent / "wren.md").exists() and not registry.roster_file("Wren").exists()
    assert registry.lookup("Mary", "sea") and not registry.lookup("Wren")

"""Author reusable scenarios and resolve a player's selection into a campaign."""
import argparse
from datetime import date
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

import paths
from gm import file_lock


def library_record(directory, section):
    library = directory.parent.parent / ".scenario-library"
    record = library / section / directory.name
    if paths.is_project_mode():
        paths._check_project_tree(record, library.resolve())
    return record


def legacy_wrapper(directory):
    return (not (directory / "state.md").is_file() and (directory / "scenario.json").is_file()
            and (directory / "opening").is_dir() and not (directory / "opening").is_symlink())


def authoring_dir(directory):
    """Earlier versions kept the draft and import receipts inside a wrapper."""
    if legacy_wrapper(directory):
        return directory
    return library_record(directory, "drafts")


def scenario_files(directory):
    if (directory / "state.md").is_file():
        return directory
    return authoring_dir(directory) / "opening"


def scenario_metadata(directory, origin):
    manifest = directory / "scenario.json"
    if not manifest.is_file():
        raise ValueError(f"No scenario metadata at {paths.path_text(manifest)}")
    data = paths.read_json(manifest)
    if data.get("status") not in ("draft", "published"):
        raise ValueError(f"Unknown scenario status in {paths.path_text(manifest)}")
    if data.get("origin") != origin:
        raise ValueError(f"Scenario {paths.path_text(directory.name)!r} was created with /gm {data.get('origin')}")
    return data


def prepare_draft(name, origin):
    """Keep work in progress outside the library of playable saves."""
    directory = paths.scenario_dir(name)
    with file_lock(directory.parent.parent / ".scenario-library.lock"):
        work = authoring_dir(directory)
        if directory.exists() and work != directory:
            raise ValueError(f"Scenario title {name!r} is already in use. Load it or choose a new title.")
        if (work / "opening").is_dir():
            if scenario_metadata(work, origin)["status"] != "draft":
                raise ValueError(f"Scenario {name!r} is already published. Load it or choose a new title.")
            return work / "opening"
        work.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=work.parent) as tmp:
            draft = Path(tmp) / "draft"
            opening = draft / "opening"
            (opening / "characters").mkdir(parents=True)
            templates = paths.skill_root() / "templates"
            title = paths.path_text(name)
            for filename in ("state.md", "world.md", "npcs.md", "session-log.md"):
                template = (templates / filename).read_text(encoding="utf-8")
                if filename == "state.md":
                    template = template.replace("# Campaign: <name>", f"# Campaign: {title}", 1)
                    template = template.replace("**Created:** <date>", f"**Created:** {date.today().isoformat()}", 1)
                (opening / filename).write_text(template.replace("<campaign-name>", title), encoding="utf-8")
            paths.write_json(draft / "scenario.json", {"origin": origin, "status": "draft"})
            previous = Path(tmp) / "previous"
            if work.exists():
                # The published save was removed by its owner. Its old receipts must
                # not be used to resume a new draft under the same title.
                old = paths.read_json(work / "scenario.json")
                if old.get("status") != "published" or old.get("origin") not in ("new", "import"):
                    raise ValueError(f"Missing draft files at {paths.path_text(work / 'opening')}")
                work.rename(previous)
            try:
                draft.rename(work)
            except OSError:
                if previous.exists():
                    previous.rename(work)
                raise
    return work / "opening"


def publish(directory, origin):
    with file_lock(directory.parent.parent / ".scenario-library.lock"):
        work = authoring_dir(directory)
        data = scenario_metadata(work, origin)
        files = work / "opening"
        if work != directory and os.path.lexists(directory):
            if files.exists() or not (directory / "state.md").is_file():
                raise ValueError(f"Scenario title {paths.path_text(directory.name)!r} is already in use")
            files = directory  # Retrying after the completed move.
        if not (files / "state.md").is_file():
            raise ValueError("The scenario needs a state.md")
        if work != directory and files != directory:
            directory.parent.mkdir(parents=True, exist_ok=True)
            files.rename(directory)
            files = directory
        if data["status"] != "published":
            paths.write_json(work / "scenario.json", {**data, "status": "published"})
        return files


def list_scenarios(name=None):
    result = [p for p in paths.data_entries("scenarios", "state.md", name) if not p.is_symlink()]
    for directory in paths.data_entries("scenarios", "scenario.json", name):
        if directory.is_symlink() or not legacy_wrapper(directory):
            continue
        try:
            status = paths.read_json(directory / "scenario.json").get("status")
        except (OSError, ValueError) as exc:
            print(f"Skipping scenario {paths.path_text(directory)}: {exc}", file=sys.stderr)
            continue
        if status == "published" and (directory / "opening/state.md").is_file():
            result.append(directory)
    return sorted(result, key=lambda p: p.name.casefold())


def entry(kind, directory):
    info = {"kind": kind, "name": paths.path_text(directory.name), "path": paths.path_text(directory),
            "data_root": paths.path_text(directory.parent.parent)}
    if kind == "campaign":
        origin = library_record(directory, "origins")
        if not origin.is_file():
            origin = directory / ".scenario-origin.json"  # Older campaigns.
        if not origin.is_file():
            return info
        try:
            info["scenario"] = paths.read_json(origin)["scenario"]
        except (KeyError, OSError, ValueError) as exc:
            print(f"Could not read scenario title for {paths.path_text(directory)}: {exc}", file=sys.stderr)
    return info


def choices(name=None, kind=None):
    result = []
    if kind != "scenario":
        result.extend(entry("campaign", path) for path in paths.list_campaigns(name))
    if kind != "campaign":
        result.extend(entry("scenario", path) for path in list_scenarios(name))
    return result


def start(scenario, campaign_name=None):
    """Copy the complete save, including its log and current chapter, without rewriting it."""
    source = scenario / "opening" if legacy_wrapper(scenario) else scenario
    base_name = (paths.filesystem_name(paths.validate_name(campaign_name))
                 if campaign_name is not None else scenario.name)
    campaigns = scenario.parent.parent / "campaigns"
    campaigns.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=campaigns) as tmp:
        staged = Path(tmp) / "campaign"
        shutil.copytree(source, staged, symlinks=True)
        paths._check_project_tree(staged, staged.resolve())
        if not (staged / "state.md").is_file():
            raise ValueError("The selected scenario has no state.md")
        with file_lock(campaigns.parent / ".scenario-library.lock"):
            target = campaigns / base_name
            number = 1
            while os.path.lexists(target):
                if campaign_name is not None:
                    raise ValueError(f"Campaign name {campaign_name!r} is already in use")
                number += 1
                target = campaigns / f"{base_name}-{number}"
            origin = library_record(target, "origins")
            origin.parent.mkdir(parents=True, exist_ok=True)
            paths.write_json(origin, {"scenario": paths.path_text(scenario.name)})
            try:
                staged.rename(target)
            except OSError:
                origin.unlink(missing_ok=True)
                raise
    return target


def load(name, kind=None, campaign_name=None):
    if campaign_name is not None:
        if kind == "campaign":
            raise ValueError("--as names a new campaign when loading a scenario")
        kind = "scenario"
    matches = choices(name, kind)
    if not matches:
        raise ValueError(f"No matching campaign or playable scenario: {name!r}")
    if len(matches) > 1:
        return {"status": "choose", "choices": matches}
    selected = matches[0]
    if selected["kind"] == "campaign":
        return {"status": "resumed", **selected}
    campaign = start(Path(paths.filesystem_name(selected["path"])), campaign_name)
    return {"status": "started", **entry("campaign", campaign)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="List campaigns and playable scenarios with their data roots")
    for command in ("new", "publish", "load"):
        action = commands.add_parser(command)
        action.add_argument("name")
        if command == "load":
            action.add_argument("--kind", choices=("scenario", "campaign"))
            action.add_argument("--as", dest="campaign_name", metavar="CAMPAIGN")
    args = parser.parse_args()
    try:
        if args.command == "list":
            result = choices()
        elif args.command == "load":
            result = load(args.name, args.kind, args.campaign_name)
        elif args.command == "new":
            result = {"opening": paths.path_text(prepare_draft(args.name, "new"))}
        else:
            files = publish(paths.scenario_dir(args.name), "new")
            result = {"status": "published", "scenario": paths.path_text(args.name), "opening": paths.path_text(files)}
        print(json.dumps(result, ensure_ascii=False))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Scenarios: {exc}\n")


if __name__ == "__main__":
    main()

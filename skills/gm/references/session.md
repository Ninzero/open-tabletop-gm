# Load, save and end a session

Replace the quoted plugin root and example arguments with their actual values. Keep each launcher invocation a separate host command.

## Load

1. With no name, list the available entries. Present campaigns as “Resume” and scenarios as “Start a new campaign”, showing the source when titles repeat. Load the selected entry with its `--kind campaign` or `--kind scenario` and data root. With a name alone, run the load command directly.

   ```bash
   python3 -B "<plugin-root>/scripts/gm.py" scripts/scenarios.py list
   python3 -B "<plugin-root>/scripts/gm.py" scripts/scenarios.py load "NAME"
   ```

   On `choose`, use `ask_question` to distinguish the listed actions and sources, then repeat the load with the selected kind and root. Use `--as "CAMPAIGN NAME"` when the player names a new run. The default is the scenario title, followed by `-2`, `-3`, etc. when occupied.

   ```bash
   python3 -B "<plugin-root>/scripts/gm.py" --data-root "CHOSEN_DATA_ROOT" scripts/scenarios.py load "NAME" --kind scenario
   ```

   On `resumed`, continue the existing save. On `started`, the independent campaign copy is ready. Tell the player its name so they can resume it later. Use the returned `path` for file edits and the returned campaign `name` for every `NAME` below. For every subsequent launcher call put `--data-root "CHOSEN_DATA_ROOT"` immediately after `gm.py`. Check the returned campaign's system version.

   A saved campaign folder copied to `scenarios/<title>/` is immediately playable when it contains `state.md` at the top level. The new table inherits the entire folder, including character sheets, session counts, logs, chapter pointers and recap history. A player can use any saved point as the start of another run.

   ```bash
   python3 -B "<plugin-root>/scripts/gm.py" --data-root "CHOSEN_DATA_ROOT" scripts/migrate_system_version.py "CAMPAIGN NAME" --check
   ```

   Exit 0 means the system version is present or the save uses a custom header. For exit 1 ask the table to choose a version, then run `scripts/migrate_system_version.py "CAMPAIGN NAME" --version 2014 --yes` with the selected value. On exit 2 report the missing state. Use the saved party when present. If the party is empty or the player wants a new character, offer pregenerated sheets or character creation in the campaign's own `characters/` directory. For a newly started table, sync the cast with `scripts/name_registry.py sync --campaign "CAMPAIGN NAME"` before the opening snapshot.
2. Read `references/gm-core.md`, the active system and `state.md`, along with the available world notes, NPC index and active character sheets. For an imported campaign follow the current chapter pointer as play reaches it. Keep future chapters and the full log out of the opening context. Read `references/companions.md` for active companions.
3. Ask for display mode (off, local, LAN, LAN with autorun) and dice mode (players or auto). Bind this game to the actual conversation ID supplied by the host or SessionStart hook. If the host omits it, manual play and saves are available. For a global game, include the hook workspace with `--workspace "WORKSPACE"` when binding and unbinding. Never substitute a workspace-wide ID. Read the last completed recap, then record the new opening snapshot. Repeating load in this session preserves the opening state.

   ```bash
   python3 -B "<plugin-root>/scripts/gm.py" --data-root "CHOSEN_DATA_ROOT" scripts/autosave_checkpoint.py --bind "NAME" --session-id "CONVERSATION_ID"
   python3 -B "<plugin-root>/scripts/gm.py" --data-root "CHOSEN_DATA_ROOT" scripts/session_recap.py diff --campaign "NAME" --latest
   python3 -B "<plugin-root>/scripts/gm.py" --data-root "CHOSEN_DATA_ROOT" scripts/session_recap.py begin --campaign "NAME" --session-id "CONVERSATION_ID"
   ```

   If the host supplies no ID, begin once with `--new-session` and keep the returned ID in this conversation for subsequent recap operations. Existing pre-upgrade openings can still be ended or discarded with the original unscoped CLI outside a host conversation.

4. For display mode, read `scripts/startup.md` and register this campaign before pushing sidebar stats. If a graph exists, fetch local context with `scripts/gm_graph.py scene-context --campaign "NAME" --place "LOCATION" --present "NPC_IDS"`. Offer graph initialization on older saves. If the save contains prior play, recap the latest changes and continue from its current decision, including on the first load of a copied scenario. For an unplayed opening, present the starting scene.

## Save

1. Run `--check core` through the launcher before changing any files. On exit 3 follow `references/setup.md`. Check sheets for previously applied damage, items and XP. Write character changes, current situation, clock, quests, factions, NPCs and recent events. Preserve pinned facts. Summarize older events in the continuity archive and append the session entry once. Update the structured chapter pointer or dynamic beats where play advanced.
2. Sync the named characters and roster, then extract relationships from the latest entry. Use the same save sequence for Chinese logs. Canonical names, factual phrases such as 艾琳背叛了洛安。 and headings such as ## 第 3 场 support local extraction.

   ```bash
   python3 -B "<plugin-root>/scripts/gm.py" --data-root "CHOSEN_DATA_ROOT" scripts/name_registry.py sync --campaign "NAME"
   python3 -B "<plugin-root>/scripts/gm.py" --data-root "CHOSEN_DATA_ROOT" scripts/gm_graph.py extract --campaign "NAME" --last-session-only --deterministic --apply
   ```

   Report which files were saved. If the graph step fails, retain the turn and written files, report the diagnostic, and retry this command after resolving it. Never reapply the turn's damage or awards on a graph retry.

## End, abandon and recap

- **End** completes the save, updates the session count once, and records the delta with `scripts/session_recap.py end --campaign "NAME" --session-id "CONVERSATION_ID"`. Request a reflection from each connected companion. For companions voiced by the GM, update the journal from acknowledged events in this session. Verify the display tail if active. Then unbind the host conversation if it was bound.
- **Abandon** asks the player to confirm discarding unsaved turns. On confirmation run `scripts/session_recap.py discard --campaign "NAME" --session-id "CONVERSATION_ID"`, then release its host binding.
- **Recap** uses `scripts/session_recap.py diff --campaign "NAME" --session-id "CONVERSATION_ID"` for this conversation's most recently finished session. Use `--latest` for the last session finished anywhere in the campaign.

```bash
python3 -B "<plugin-root>/scripts/gm.py" --data-root "CHOSEN_DATA_ROOT" scripts/autosave_checkpoint.py --unbind --session-id "CONVERSATION_ID"
```

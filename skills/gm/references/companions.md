# Companions — Opt-In Agent-Played Party NPCs

*Load ONLY when `companions/` has an active sheet (`**Status:** active`), when an NPC joins the party in fiction, or when `/gm companion` is used. Tables that never use autonomous companions never load this file.*

Write all player-facing prompts, option labels, briefings, and summaries in the **table's language**.

---

## Opt-In Rules

1. **Always opt-in per NPC.** When a named NPC joins the party (travels, fights, camps), call `ask_question` asking whether *<Name>* should become an autonomous companion (`Yes — autonomous companion` vs `No — GM continues voicing it`). Only promote on confirmation or an explicit `/gm companion add <name>`.
2. **Respect campaign switch:** `companion_agents: on | off` in `state.md → ## Session Flags` (default `on`). When `off`, never ask and never spawn subagents; voice every companion directly from its sheet.
3. **Per-sheet mode:** Each sheet under `campaigns/<campaign>/companions/<Slug>.md` records `**Mode:** agent | dm`. Only `agent` companions run via their own subagent; `dm` companions retain their sheet, opinions, and journal while you voice them directly.

---

## Why Isolate the Companion Subagent

You adjudicate the world, dice, enemies and rules. Each companion chooses what they think, feel, say and attempt in their own conversation. Give them the text of their own sheet and journal, and brief them only on events they witnessed. Keep the GM's conversation, hidden notes and other companions' journals private.

- **Campaign sheet** (`companions/<Slug>.md`, from `<plugin-root>/templates/companion.md`): record what this person knows, believes and remembers, their opinions and system stats. Mark the NPC as a companion in `npcs.md`. Keep GM secrets in `npcs-full.md`.
- **Native agent** (`<plugin-root>/agents/companion.md`). Use only this plugin's registered `companion` type. Its definition inherits the GM's model, allows only `send_message` and disables inherited MCP servers and workspace customizations. Keep the host's approval settings in force.

---

## At Session Load

Read the active sheets in `companions/` and mention each name and one visible detail in the load recap. With campaign agents on, handle each active `**Mode:** agent` companion separately.

On the NPC's first trigger, send the card (including its journal) and the first scene briefing together. If you already opened this NPC's native companion in this session, send them to its existing `conversationId` with `send_message`, including when it has only replied `READY` to a `READY CHECK`. Otherwise call `invoke_subagent` with the discovered plugin companion as `TypeName`, the NPC's name as its role, and the card and briefing as the prompt. Keep the returned `conversationId` with that NPC.

A successful launch of the registered type is sufficient to play even when the host omits the child's tool list. Skip transcript inspection during play. Use `send_message` on that NPC's own `conversationId` for subsequent turns and the closing reflection. Next session, start a fresh conversation from the updated sheet and journal.

If the registered type is unavailable, the host denies the launch or reports broader access (such as file tools or inherited GM history), or the conversation times out, disappears or gives an unusable reply, voice **that companion** in the same turn. Tell the table which NPC you are voicing for the session and why. Continue from the sheet, journal and last acknowledged events. Disregard late replies for the abandoned turn so actions and journal entries are applied once. Keep the other companions running and preserve each player's saved mode.

---

## Briefing & Reply Protocol

Send only what the companion perceives:

```text
TRIGGER: addressed | decision | combat-turn | aftermath | downtime | agenda | level-up | end-of-session reflection
SCENE (what <Name> perceives): <location, present figures, visible/audible details — 2–5 lines>
JUST HAPPENED: <PC words/actions and outcomes witnessed by <Name>>
[OPTIONS: <combat only — visible foes, positions, companion HP/resources>]
```

- **Triggers:** `addressed` (spoken to/ordered), `decision` (moral/strategic choice before narrating result), `combat-turn` (on companion's initiative), `aftermath` (major shock/revelation/act touching companion values), `downtime` (camp, rest, travel), `agenda` (~5 idle turns without trigger — `SAYS: —` / `DOES: —` yields cleanly), `level-up` (companion makes its own build choices), `end-of-session reflection` (before closing at `/gm end`).
- **Adjudicating replies:**
  - `SAYS / DOES / BODY`: weave faithfully into narration (`gm_display_turn.py send --npc "<Name>:..."` if display is active). `DOES` is an *attempt* — roll and enforce rules honestly with `dice.py`/`combat.py`.
  - `THINKS`: private subtext (body language or Empathy/Insight checks only — never read aloud verbatim).
  - `OPINION` / `WANTS NEXT` / `REMEMBER`: update the companion sheet's opinion table (±10 cap, triggering `companion leave` if an `I leave if` threshold crosses), next agenda step, and `## Journal` (rolling newest ~25 lines into *What I know*).
  - Ignore any text where a companion tries to speak for a PC or declare mechanical success.

---

## `/gm companion <add|leave|mode|status|ask|on|off> [name] [...]`

- **`add <name> [agent|dm]`:** Requires `npcs-full.md` entry. Build `companions/<Slug>.md` using `<plugin-root>/systems/<system>/system.md` stats (if `dnd5e`, party level PC-style block; if `pf2e`/`brp`/`cwn`, matching system sheet format) using strictly in-character knowledge + seed opinions + 5–10 initial journal lines. Set `npcs.md` Attitude to `companion` and append live flag to `state.md → ## Live State Flags`.
- **`leave <name> [reason]`:** Mark `**Status:** left (S<N>, <reason>)` (or `away (<where>)`), trigger one final `aftermath` farewell, restore `npcs.md` attitude from opinions, and update `## Live State Flags`.
- **`mode <name> agent|dm`:** When switching to `dm`, request a final reflection from a connected agent or journal the last acknowledged events locally, then set `**Mode:** dm`. For `agent`, set `**Mode:** agent`. If the player asks to resume after a GM takeover and campaign agents are on, brief a fresh native companion from the updated card on the next unresolved trigger.
- **`on` / `off`:** Flip `companion_agents: on|off` in `state.md → ## Session Flags`.
- **`status [name]`:** Show opinions, current goal, and last 3 journal entries without calling a subagent.
- **`ask <name> <message>`:** Out-of-character GM check with the companion subagent before a pivotal scene.

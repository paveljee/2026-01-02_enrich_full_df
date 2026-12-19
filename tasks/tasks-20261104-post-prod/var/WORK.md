# 2026-12-18 — Final 29 implementation

- At HEAD 6a62f40 on aicode/feat/match-ineligible. Operator approved var/HUMANS.md § revised, implementation now authorized: small new inline detour-ai-augment Pixi task, minimal detour changes, no main rerun. Advance reused 20261118 checkout to new tag on staging merge. Follow var/HUMANS.md revised from line 471; HUMANS.md read only. Git read-only; no repl/detour execution. Designated data/scisci_process.duckdb absent; no other data accessed. Use Pixi default, TMPDIR=/dev/shm for low disk.
- Reviewed full pyproject.toml + AI augment README, all prior run reports, release/history, population-matching at e9c1a74, launch through replay and publish code, using both paveljee skills. Source-only: SHA-256 of original 29-row Markdown reconstructed from TOML comments matches a58da805937eae3df25d2a1b75b0322c361d102c69277898f1242212c2ce48b3. 3/6/20 SSN tiers; 8+6+15 staging categories. bcb34fd config six-ID mask pin 7213cd93… unchanged. No actual mask/donor/production checks here.
- Best all-mode3 run evidence: f31c9d0 (Nov 13 archived HCR algebra README:97): 19,786→15,726→13,421. Operator listing: selected read-only Nov 11 15:03 scisci_process_all_mode3.duckdb (5.6G), not Nov 4 .backup. all_mode3_20261111_145224 follows b01f73b (14:50:02 Toronto) introducing Step 10 outerdict_mask_excluded. Config hash matches b01f73b. Strong timing evidence, not DB hash/producer proof. Operator computed SHA-256 23ec79ce41357ddfe1ebfe11e110f22b875bd533d760eb5954de24c81606a7e2 and saved scisci_process_all_mode3.duckdb.sha256sum beside the DB on the host; no local copy. Preparation on host should verify this pin, 19,786 outerdict_stub, 4,060 outerdict_mask_excluded and 29-ID coverage. config.repl.all_mode3.json last changed ffdd203, same Git blob as HEAD, SHA-256 74ad287b3c2b46aa078d54056ca616c1dd45fa607480589b2f32b41df52bd309; all 34 input hash declarations match config_repl_20261118.json.
- Point 4 clarified: pre-AI source-card parity with a future author-ID resolver, not existing mode-1 membership. XLSX = all award SourceKeys whose unmodified first/last pair equals target or is linked to it by the same nonempty resolved author ID. No fuzzy cross-links: v1 is normalized surname + first-token containment (tests/test_xlsx_name_matching.py:243), not literal equality. Compare expected population SourceKeys independently to selected Step 7 payloads. DOCX = original sampled blueprint's ordered tuple unchanged, never import alias rows. SSN = one genuine enriched row identified by authoritative mask ID. Step 10 modes classify profiles, not input rows; old match metadata isn't an ID-membership test. DOCX complete for 8 partition-2, not 21 partition-4 by source definitions. No new DOCX rule.
- Proposed prepare-29: exact population_names pairs (59,665 rows, 4 excluded, 19,786 keys), fresh resumable redacted OpenAlex log using existing helpers, protect six vetted values (3 agree + 3 manual), review 23 proposals and all affected source links, freeze mask + pinned 29 serialized blueprints. Preflight donor coverage by actual SSN author_id fragments, independent of alias grouping. Retain canonical 307 keys, single original draw and rnd, dedupe XLSX by source, preserve DOCX, select one SSN, no imported draws or Codex records. Never silently invent a missing SSN. Validate unchanged ordered DOCX contents.
- Single optional overlay in unprotected backend ai_augment_context.py loader after unchanged _derive; 207/67/33 → 207/96/4, 5 multidraw, 278 unchanged. Hash-check even under managed child launches. Dashboard queue + Backend init, pull, commit and replay all rely on same blueprints. Test against real cohort candidate pins and draw manifest before paid runs.
- Reuse prod 20261125 config, not dev 2c91283 (78 merged). 20261118 checkout last documented release-batch-9 + supervisor limit patch, now in 2af049a. Preserve local configs and artifacts, including sibling detour DB; new replay/CAS/output/log/Lima and isolated NiceGUI storage shared by Dashboard and exports (old state caused 67 vs 47 on Nov 25). Use dated config explicitly. Track release map separately; freeze replay, export three forms, replay isolated copy. No production operations performed.
- Resolved XLSX metadata proposal: define v3 once in main pipeline helpers and call it from prepare-29, retaining ktp.xlsx_match as JSON text with ktp.xlsx_match_rule=v3, no old token metadata. Recover only original rows per literal NameKey before separate author-ID collation. No changes to config, version validation, Step 7 dispatch or Step 10 checks.
- Revised §§5–9: retain serialized blueprints and counts. Verify approved ID against pinned mask at freeze, not as a new Backend dependency. Loader verifies pinned artifact, original ordered DOCX, single SSN and identity invariants. Check XLSX SourceKey coverage, rendered source parity, and no duplicate completed attempts. Same deployment. Scope includes shared XLSX v3 helper only in main.

## Progress
- Operator owns staging, unstaging, commits and syncing. Mac dev previously received staged collect with preview; no automatic sync. Production remains at release-batch-9. For review transfer the full code change together, including shared vars, protected constant removal and all updated consumers.
- Operator approved the five reuse fixes and moving COMPACT_JSON_SEPARATORS to src/helpers/vars.py (sole protected exception: move definition & direct imports). Implemented; pyproject blob 31a31de at verification. collect/review only. Verified one shared definition, seven direct imports and fixed independent v3 expected bytes. Duplicate A,A for A,B failed to raise before the load_rows fix; now covered. 26 preparation/XLSX + 62 age, API and Martin serializer tests passed. Ruff, scoped diff check and focused default/strict mypy passed. No paid calls or production DB access.
- Operator ran Mac preflight. Prod 441ae9a896d021d5cd5ecce66b5aaaa318bfa2ff8ac469b1f5c34f9c3d148fae, donor and config and seed mask pins match. 59,665 each, original 310 identical, 307/19786 stubs, 4060 excluded, SSN keys 304/19482. Of 34 resources three OpenAlex hashes differ (logs and titles parquet); validate exact versions. Six manual names: Kurth, Mi, Nielsenlo, Arai, Bradford, Gao.
- Mac step 2 requested: pixi run -q -e detour-ai-augment prepare-29 collect. User requested breakdown before approval: added preview raw→joined→trimmed→reused/new and default-no prompt. At $0.001/search and $6.48 available user can top up $15 to cover worst case immediately. Await counts, first results and status. No paid searches here.
- Workspace at first gate: pyproject.toml inline collect/review (freeze removed), XLSX helper & rule, unit tests. Operator owns production README edits at run start; use notes below only for later guidance in chat. Real 29 need host collection and review; database, mask, log and live calls unavailable to agent. Do NOT tell operator to freeze before 29 reconciled & human review.
- As approved, held detour production change until real match feasibility established. Next stage already drafted and tested in separate Pixi code copy /dev/shm/prepare29-XkaLozWF (do NOT refresh with shadow before saving). Once feasible reconcile draft hookChanges, pendingTask, pendingTests and pendingBrowser against then-current files (helpers d, ai, replace); do not overwrite newer staged or worktree edits. The temporary disk copy predates human edits and import/SQL changes. Never replace pyproject.toml from it. For reference only: src/detours/detour_ai_augment/src/backend/helpers/data_models/ai_augment_context.py, pyproject.toml prepare-29, tests/backend/test_prepare_29.py, tests/control_centre/test_ui_e2e.py; use ctx.RESOLVED_29_CATEGORIES in task rather than repeating three. Confirm checksum/live draft and rerun tests. Synthetic 307→29 freeze/loader/rejection, real Store pull, commit, validation, IPC, replay, queue, TXT and Martin export passed in test copy (12/12); strict mypy on all 3 detour files passed; Mac Chrome rendered-card test needed (no Chrome or Playwright Chromium here). Next after approval: freeze and dated config generated on host, real ranked candidate preflight per notes below, secure artifact handoff, advance checkout & guide to start. No Git writes.




## from unsolicited README change
#### Preparation and preflight (operator procedure, not a record of completed runs)

Run from the development checkout, with the production checkout at
`$HOME/2026-01-02_enrich_full_df_20261118`. The read-only inputs for the
December task are:

| Input | SHA-256 reported by operator |
|---|---|
| Production `data/scisci_process_20261118.duckdb` | `441ae9a896d021d5cd5ecce66b5aaaa318bfa2ff8ac469b1f5c34f9c3d148fae` |
| Development `data/all_mode3/scisci_process_all_mode3.duckdb` | `23ec79ce41357ddfe1ebfe11e110f22b875bd533d760eb5954de24c81606a7e2` |
| Development `config.repl.all_mode3.json` | `74ad287b3c2b46aa078d54056ca616c1dd45fa607480589b2f32b41df52bd309` |

The operator's preflight found identical first 310 draws, 59,665 award rows
in each database, and 307 versus 19,786 NameKeys. Of 34 registered resources,
only the OpenAlex author and paper title logs and the derived paper titles
Parquet differed. The all-mode3 database has 19,482 SSN-bearing NameKeys.
This does **not** guarantee coverage of the 29 reviewed IDs.

1. `pixi run -q -e detour-ai-augment prepare-29 collect` prints the exact
   population, joined and trimmed query counts and proposed new searches.
   Confirm with `y` after checking the budget. This operation alone makes
   paid requests. Resume with the same command. Only the new
   `data/openalex_author_search_log_population_20261218.jsonl` is reused;
   the completed log is pinned in `config.repl.json`.
2. `pixi run -q -e detour-ai-augment prepare-29 review` is offline.
   Inspect `tmp/review_20261218.tsv` against the 29 sampled identities and
   the original six decisions. Resolve any discrepancies in
   `tmp/manual_outerdict_mask_20261218.json`, **not** the six-ID source.
   Rerun review after edits. Check aliases, draw-first differences, award
   additions/removals and the actual SSN evidence. The draft is retained.
3. Only after human approval, run
   `pixi run -q -e detour-ai-augment prepare-29 freeze`. This publishes
   the reviewed mask over the six-ID version, updates its hash and produces
   `config_ai_augment_prod_20261218.json` and the private
   `data/ai_augment/resolved_singular_outerdicts_20261218.jsonl`.
   Preserve the review report, input pins and printed queue order.
   XLSX v3 recovers literal originating award rows before author-ID
   collation; DOCX comes unchanged from the sample; SSN is one enriched
   record for the approved ID. The existing pipeline still selects v2.
4. Before tagging, test the actual dated config with the production source,
   frozen artifact, release map, empty replay and isolated CAS. Check
   the ranked operator candidates as well as the reviewed identities.
   In the development checkout run:

   ```sh
   pixi run -e default python -m pytest tests/test_xlsx_name_matching.py
   pixi run -e detour-ai-augment python -m pytest \
     src/detours/detour_ai_augment/tests/backend/test_prepare_29.py \
     src/detours/detour_ai_augment/tests/control_centre/test_ui_e2e.py::test_resolved_29_card_sources_in_browser
   ```

The following read-only source check uses temporary launch paths before
tagging. It does not initialize a Store, start Lima or change the production
checkout. It exercises the operator test's actual candidate assertions with
the **dated** configuration, not the default development configuration.

```sh
pixi run -e detour-ai-augment python - <<'PY'
import json, os, tempfile
from collections import Counter
from pathlib import Path

with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    os.environ["NICEGUI_STORAGE_PATH"] = str(root / "nicegui")
    os.environ.pop("NICEGUI_REDIS_URL", None)
    from src.detours.detour_ai_augment.protected.src.backend.server import configure_runtime
    from src.detours.detour_ai_augment.protected.src.backend.helpers.vars import REPLAY_LOG_KEY
    from src.detours.detour_ai_augment.protected.tests.operator.test_operator_e2e import (
        operator_workflow_candidate_namekeys,
    )
    from src.detours.detour_ai_augment.src.backend.helpers.data_models.ai_augment_context import (
        RESOLVED_29_KEY,
    )
    config = json.loads(Path("config_ai_augment_prod_20261218.json").read_text())
    host = Path.home() / "2026-01-02_enrich_full_df_20261118"
    config["db_file"] = str(host / config["db_file"])
    config["rollout_cas_dir"] = str(root / "cas")
    replay = root / "empty.jsonl"
    replay.touch()
    config["files_config"][REPLAY_LOG_KEY]["path"] = str(replay)
    path = root / "preflight.json"
    path.write_text(json.dumps(config))
    resolved = configure_runtime(path)
    assert len(operator_workflow_candidate_namekeys(path, randomize_target=True)) == 7
    del config["files_config"][RESOLVED_29_KEY]
    path.write_text(json.dumps(config))
    before = configure_runtime(path).ai_augment_singular_outerdict_blueprints
    after = resolved.ai_augment_singular_outerdict_blueprints
    assert Counter(b.ai_augment_cohort.value for b in after) == {
        "ground_truth": 207, "no_ground_truth": 96, "ineligible": 4,
    }
    changed = [b for a, b in zip(before, after, strict=True) if a.serialize() != b.serialize()]
    assert len(changed) == 29
    for b in changed:
        assert resolved.blueprint_for_namekey(b.namekey) is b
        print(b.draw_number, b.namekey.to_json_key(), b.ssn_innerdicts[0].data["ktp.fragment"])
PY
```

Compare the printed list with the approved report and freeze output.

#### Production handoff (operator procedure)

Reconcile the November 18 checkout's local changes before advancing to the
reviewed staging merge tag. With all processes stopped, archive November's
`data/output`, `data/ai_augment` (including CAS and replay), Dashboard logs,
NiceGUI storage and **the sibling**
`data/scisci_process_20261118__detour_ai-augment.duckdb`.
Retain the mode-400 source. Verify the tag and locked installation. Provision
fresh output, CAS and an empty replay log at the dated config paths. Copy
the frozen file securely into the fresh artifact directory, verifying its
pin. Never start the Backend against an archived log. The donor database
and population searches are not runtime dependencies.

Use the November 25 procedure above for a fresh Lima deployment, audit
checks, authentication, Backend environment and Dashboard startup, with
these changes:

- Explicitly use `--config config_ai_augment_prod_20261218.json` throughout.
  Use a new Dashboard log and export the same fresh
  `NICEGUI_STORAGE_PATH="$PWD/.nicegui-20261218"` for the Dashboard and
  all three publication commands. The default Pixi launchers use the
  development configuration.
- Bootstrap the full Backend with a resolved target (pilot.1, Bin Gao),
  `--new --yes`. Stop it, repin the replay hash, restart `--ipc-only`,
  and Query IPC. Expect 307 total, 207 ground truth, 96 no ground truth,
  4 ineligible, 303 ready and 0 completed. The original 278 non-target
  blueprints must be unchanged.
- Stop IPC-only and Probe. Check Backend API and IPC unavailable, Lima/SSH
  and Codex/auth available. Queue only the 29 printed draws, not all 96
  no-ground-truth rows. Verify 29 queued and 274 ready **before Start**.
  Record `dashboard runs 20261218` and the new map hash separately from
  the running checkout.
- After 29 completed, stop queue processing, Query IPC and shut down.
  Preserve replay, CAS, Dashboard storage and log. Repin a copy for
  replay, never the authoritative original for a new launch. Check DOCX,
  Markdown and Martin exports against exactly the 29 identities and
  completed attempts; replay independently into a disposable projection.
  Record actual outcomes and hashes separately.

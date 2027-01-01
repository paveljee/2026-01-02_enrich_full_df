#!/bin/zsh

# ===============================================
# KTP RI pipeline: AI augmentation detour.
# Production runs started on 2026-12-18 UTC-5,
# aiming to release the outputs as a batch of
# all remaining, ineligible namekeys with missing
# manually extracted data (n=29) 
# `ktp.release_batch="dashboard runs 20261218"`,
# in draw order. 4 more namekeys will remain ineligible
# for runs because they have already been shared
# in prior releases (namely, three were shared in 
# batch/subset 8 and one was a duplicated namekey
# shared in subset 7); as such, these 4 of 33 are 
# not included in this batch and the 29 are.
#
# This batch officially concludes AI augmentations 
# of the 307 namekeys sample.
#
# To make the 29 ineligible namekeys eligible, I 
# resolve the remaining issues for all 29 (reasons 
# are listed in the a58da80 file in the comments to
# [tool.pixi.tasks.review-of-29] in pyproject.toml,
# as of commit 44e2de0). I do that using a combo
# of OpenAlex name resolution and manual resolution;
# I manually review and confirm the manual OuterDict
# mask file. The original plan was to properly
# wire in this solution into the main pipeline; the
# closing deadline has forced me to postpone this
# (see `aicode/feat/population-matching` branch, 
# at the time of writing this - at commit e9c1a74),
# and instead pursue a hotfix that intervenes
# at the detour-ai-augment level and unlocks the 
# 29 namekeys while wiring in the manual changes
# introduced through the manual OuterDict mask
# directly into dashboard-level data. See that
# hotfix implemented in detour-match-ineligible-29.
#
# General notes from 2026-11-02 runs apply.
#
# Unlike 2026-11-25 runs, the repo from 2026-11-18 
# runs is not reused. The decision to reproduce
# the entire repository was made due to code changes
# introduced to "unlock" the ineligible namekeys for
# augmentation runs (detour-match-ineligible-29).
# The dashboard log is new too. The Lima instance 
# for AI Agent Runtime is also recreated.
# ================================================

# continued on 2026-12-29, as soon as the
# upstream eligibility patch was ready to
# unlock the 29 namekeys for augmentation.

# Run all commands below under the macOS Terminal, 
# `/bin/zsh`, because it will be used moving forward 
# for the runs.

# ====== below copied from 2026-11-18. ai edits  ======

PWD_20261102="$HOME/2026-01-02_enrich_full_df_20261102" # prior run for reuse

# Clone the GitHub repo and make it the workdir:
PWD_20261118="$HOME/2026-01-02_enrich_full_df_20261118"
git clone https://github.com/paveljee/2026-01-02_enrich_full_df.git "$PWD_20261118"
cd "$PWD_20261118"

# The tag below was added after 2026-11-02 runs.
# It is a few commits ahead of the original 
# commit `3200cf03` that was used at the time of
# those runs, but nothing has changed since beyond
# configs, paths, and docs.
git checkout tags/release-batch-9
# M	src/detours/detour_ai_augment/README.md
# Note: switching to 'tags/release-batch-9'.
#
# You are in 'detached HEAD' state. You can look around, make experimental
# changes and commit them, and you can discard any commits you make in this
# state without impacting any branches by switching back to a branch.
#
# If you want to create a new branch to retain commits you create, you may
# do so (now or later) by using -c with the switch command. Example:
#
#   git switch -c <new-branch-name>
#
# Or undo this operation with:
#
#   git switch -
#
# Turn off this advice by setting config variable advice.detachedHead to false
#
# HEAD is now at 6b9b0a2f detour ai augment prod runs report: upd status line     

# Prefer Linux over macOS for prod runs for reproducibility
# where possible - although will have to switch over to
# macOS for AI augmentation detour runs, see below.

# Provision a fresh Lima instance while using some known
# image - just reuse the config we already have; resources
# there should be enough for everything:
mkdir ./tmp
# Remove prior runs' instance
limactl remove detour-ai-augment-prod-20261102  # success
export MOUNT_DIR_YAML="$PWD"
export GUEST_MOUNTPOINT_YAML="$MOUNT_DIR_YAML"
# Change instance name to match current runs
export LIMA_INSTANCE="detour-ai-augment-prod-20261118"
export LIMA_START_TIMEOUT="25m"  # as in deploy.sh
# The below are read-only mounts for config:
export SSN_V2="/Volumes/home/anonymous/sciscinet/v2/hf/xet"
export HCR_XLSX="/Volumes/Users/Anonymous/Workshop/20250416T1600Z_Nancy_Baxter_Andrea_Tricco_collabs/2024-Historical-Highly-Cited-Researchers-lists - final"
export KTP_DOCX="/Volumes/Users/Anonymous/Workshop/20250416T1600Z_Nancy_Baxter_Andrea_Tricco_collabs/analyses/2026-01-02_enrich_full_df/data/manual_extractions"
# Reuse some of heaviest artifacts from prebuilt prior:
export PIPELINE_HEAVY="/Volumes/home/aicode/2026-01-02_enrich_full_df/data/output"
# These lines cover the YAML template and start command:
sed -n '293,385p' src/detours/detour_ai_augment/protected/src/agent_runtime/deploy.sh | awk '
  /^param:/ || /^portForwards:/ || /^provision:/ { skip=1; next }
  /^EOF$/ { skip=0; print; next }
  skip && /^[^[:space:]#]/ { skip=0 }
  !skip && /^mountType:/ {
    for (i = 1; i <= 4; i++) {
      name = (i == 1 ? "SSN_V2" : i == 2 ? "HCR_XLSX" : i == 3 ? "KTP_DOCX" : "PIPELINE_HEAVY")
      print "  - location: \"$" name "\""
      print "    mountPoint: \"$" name "\""
      print "    writable: false"
    }
  }
  !skip { print }
' > ./tmp/start-lima.sh
which bash  # /opt/homebrew/bin/bash
bash --version  # GNU bash, version 5.3.8(1)-release (aarch64-apple-darwin24.6.0)
which limactl  # /opt/homebrew/bin/limactl
limactl --version  # limactl version 2.2.0
bash ./tmp/start-lima.sh  # success

# Copy via macOS (!) terminal the binary linux_arm64 duckdb extension
# splink_udfs v1.5.1 into the working directory:
mkdir "$PWD_20261118/.duckdb/extensions/v1.5.1/linux_arm64"
cp /Volumes/home/aicode/.duckdb/extensions/v1.5.1/linux_arm64/splink_udfs.duckdb_extension "$PWD_20261118/.duckdb/extensions/v1.5.1/linux_arm64/splink_udfs.duckdb_extension"
cp /Volumes/home/aicode/.duckdb/extensions/v1.5.1/linux_arm64/splink_udfs.duckdb_extension.info "$PWD_20261118/.duckdb/extensions/v1.5.1/linux_arm64/splink_udfs.duckdb_extension.info"
# Copy via macOS (!) terminal older main pipeline artifacts -
# they will be useful for integrity checks:
rsync -avh "$PWD_20261102/tmp/hcr_cards_subset0_20261102T1817Z_enrich_full_df_20261102" "$PWD_20261118/tmp/"  # success
rsync -avh "$PWD_20261102/tmp/20261102_131723_enrich_full_df_20261102" "$PWD_20261118/tmp/"  # success

# Log into the provisioned Lima instance and use it moving forward,
# remembering to pass the needed env vars from host:
limactl shell "$LIMA_INSTANCE" -- env PWD_20261118="$PWD_20261118" bash
which bash  # /usr/bin/bash
bash --version  # GNU bash, version 5.2.21(1)-release (aarch64-unknown-linux-gnu)

# Note about decision from 2026-11-02 runs not to redownload
# the SciSciNet v2 and Clarivate's HCR data and not to
# rebuild some of the heavy secondary input files applies
# to these runs just the same.
# Create the main pipeline output dir:
mkdir ./data/output
# Create and hash an empty file for the fresh 
# AI augmentation detour's replay log:
mkdir ./data/ai_augment
replay_log="./data/ai_augment/replay_log.jsonl" && touch "$replay_log" && sha256sum "$replay_log"
# e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855  ./data/ai_augment/replay_log.jsonl

# Copy previous runs' main pipeline and AI augmentation detour configs:
cp "$PWD_20261118/config_repl_20261102.json" "$PWD_20261118/config_repl_20261118.json"
# AI augmentation detour config file path will be reused
# multiple times downstream, so it's worth to define a var:
CONFIG_AI_20261118="$PWD_20261118/config_ai_augment_prod_20261118.json"
cp "$PWD_20261118/config_ai_augment_prod_20261102.json" "$CONFIG_AI_20261118"
# Edit both via GUI to rename main db,
# rename and update hash sum for replay log,
# and fix old host paths.

# Add OpenAlex key in `.env`:
cp ./.env.example ./.env
# Edit manually.

# Download appropriate pixi binary:
PIXI_VERSION=$(awk '$1 == "pixi" {print $2; exit}' .tool-versions)
PIXI_TGZ="./tmp/pixi-aarch64-unknown-linux-musl-${PIXI_VERSION}.tar.gz"
PIXI_URL="https://github.com/prefix-dev/pixi/releases/download/v${PIXI_VERSION}/pixi-aarch64-unknown-linux-musl.tar.gz"
curl -fL -o "$PIXI_TGZ" "$PIXI_URL"
curl -fL -o "${PIXI_TGZ}.sha256" "${PIXI_URL}.sha256"
read -r PIXI_SHA256 _ < "${PIXI_TGZ}.sha256"
printf '%s *%s\n' "$PIXI_SHA256" "$PIXI_TGZ" | sha256sum -c -
# Reminder: Inside Lima VM.
# Install pixi:
mkdir -p ~/.local/bin
tar -xzf "$PIXI_TGZ" -C ~/.local/bin pixi
chmod +x ~/.local/bin/pixi
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.bashrc
source ~/.bashrc
pixi --version  # pixi 0.62.2
# Install pixi deps from lockfile:
rm -rf ./.pixi && pixi install --all --locked
# ✔ The following environments have been installed: default, detour-mode0-econ-stats, detour-ai-augment.

# Run the main pipeline using the new config:
pixi run python -m src.repl --config ./config_repl_20261118.json --new --yes
#
# =============== Attempt 1 ====================
# Quit at mid-step 10. Low RAM?
# =============== Attempt 2 ====================
# Resumed with:
# `pixi run python -m src.repl --config ./config_repl_20261118.json --resume`
# Same result - exited mid-step 10. 
# I realized the output dir did not exist;
# added that line above and ran that mkdir.
# =============== Attempt 3 ====================
# Resumed again:
# `pixi run python -m src.repl --config ./config_repl_20261118.json --resume --yes`
# Success - last step's log lines:
#      Execution Metrics      
#                            
#   Metric           Value    
#  ────────────────────────── 
#   Peak RAM Usage   3.49 GB  
#   Cards            307      
#                            
# Execution Metrics
# Peak RAM Usage: 3.49 GB
# Cards: 307
# Diagnostics report saved to: 
# data/diagnostics/20261118_153219/repl_diagnostics.md
# Success! Output saved to: 
# data/output/2024-Historical-Highly-Cited-Researchers-lists - 
# final_combined_cards.zip

# =============== Follow-up ====================
# Change the rights for the main database file to read-only:
db="./data/scisci_process_20261118.duckdb" && chmod 400 "$db" && ls -la "$db"
# -r-------- 1 anonymous dialout 564408320 Nov 18 15:49 ./data/scisci_process_20261118.duckdb

# Some integrity checks follow. These checks are the same
# as the previous 2026-11-02 runs and also the same usual
# gates that were used to establish the absence of
# main pipeline regressions across code iterations, so
# I interpret these as strong evidence of equivalence.

# Manually unzipped the output file and put the contents into:
# ./tmp/hcr_cards_subset0_20261118T2032Z_enrich_full_df_20261118
rsync -avh ./tmp/hcr_cards_subset0_20261118T2032Z_enrich_full_df_20261118/ ./tmp/hcr_cards_subset0_20261118T2032Z_enrich_full_df_20261118_edit/
# Patch today's outputs for report dates to match with prior run's:
python3 -c 'from pathlib import Path; old=b"Date of report: November 18, 2026"; new=b"Date of report: November 02, 2026"; [(p.write_bytes(data.replace(old, new))) for p in Path("./tmp/hcr_cards_subset0_20261118T2032Z_enrich_full_df_20261118_edit").rglob("*") if p.is_file() and old in (data := p.read_bytes())]'
diff -qr ./tmp/hcr_cards_subset0_20261102T1817Z_enrich_full_df_20261102 ./tmp/hcr_cards_subset0_20261118T2032Z_enrich_full_df_20261118_edit
# exited 0, indicating the outputs between the runs are identical.
# Step artifact `10_build_cards_card_partitions_df.csv` and
# `repl_diagnostics.md` were the same across the runs:
before_dir="./tmp/20261102_131723_enrich_full_df_20261102"
after_dir="./tmp/20261118_153219_enrich_full_df_20261118"
step_artifact="step_artifacts/10_build_cards_card_partitions_df.csv" &&before="$before_dir/$step_artifact" && after="$after_dir/$step_artifact" && cmp -s "$before" "$after" && echo OK || echo FAIL  # OK
repl_dx="repl_diagnostics.md" && before="$before_dir/$repl_dx" && after="$after_dir/$repl_dx" && cmp -s "$before" "$after" && echo OK || echo FAIL  # OK
# Diffs (through VS Code's Select for compare/Compare
# with selected feature) of `repl_session.log` only
# differed on timestamps, the block from resumes, and
# RAM usage (only minimally), indicating equivalence.

# =============== AI augmentation detour ====================

# The next step will be running the dashboard, which
# requires the macOS because the dashboard manages the
# Backend and the AI Agent Runtime (via Lima).
# Therefore, quit Lima and use macOS moving forward.

# Come 2026-11-19...

# As run on macOS, under Terminal, `/bin/zsh`:
rm -rf ./.pixi && pixi install --all --locked
# ✔ The following environments have been installed: default, detour-mode0-econ-stats, detour-ai-augment in '/Users/anonymous/Library/Caches/rattler/cache/envs'.

# Initialize AI Agent Runtime (on macOS):
export OPENALEX_API_KEY="$(pixi run python -c '
import os
from dotenv import dotenv_values
env_path = os.path.join(os.getenv("PIXI_PROJECT_ROOT"), ".env")
print(dotenv_values(env_path).get("OPENALEX_API_KEY", ""), end="")
')"
REPO_DIR="$PWD" bash src/detours/detour_ai_augment/protected/src/agent_runtime/deploy.sh
# Supply Yes manually when prompted.
# ✅ Lima instance created successfully
# ✅ SSH access to Lima jump host works
# Warning: Permanently added 'lima-aivm-ai' (ED25519) to the list of known hosts.
# ✅ SSH access to 'ai' through jump host works
# Warning: Permanently added 'lima-aivm-aivm-audit' (ED25519) to the list of known hosts.
# ✅ SSH access to 'aivm-audit' audit protocol works
# ✅ 'aivm-audit' rejects commands outside its read protocol
# ✅ Connected as 'ai'
# ✅ Home is '/home/ai'
# ✅ 'ai' has no passwordless sudo
# ✅ Project directory is mounted at '/Volumes/home/aicode/aivm/home/ai'
# ✅ Mounted project is writable for the Lima jump user at '/Volumes/home/aicode/aivm/home/ai'
# ✅ Mounted project is inaccessible to 'ai'
# ✅ Appendwatch is active and inaccessible to 'ai'
# ✅ Appendwatch report is readable only through 'aivm-audit' audit protocol
# ✅ Codex config exists at '/home/ai/.codex/config.toml'
# ✅ VS Code 1.130.0 installed
# ✅ VS Code extension openai.chatgpt@26.721.41059 installed
# ✅ Codex CLI 0.146.0-alpha.3.1 installed
# ✅ OPENALEX_API_KEY round-trips into the AIVM environment

# SSH into AI Agent Runtime:
ssh lima-aivm-ai
# Inside the VM, log into Codex:
codex auth
codex login status
# Logged in using ChatGPT
# Close the SSH connection.

# Continue in macOS terminal.

# Initialize Backend in IPC-only mode to hydrate Control Centre:
# ============ Initialize full Backend ====================
# Note that OPENALEX_API_KEY above and these env vars are
# reused by Backend and Control Centre dashboard later.
export FASTAPI_DETOUR_DASHBOARD_SOCKET="/tmp/detour-manual-$(id -u).sock"
export FASTAPI_DETOUR_AIVM_IDENTITY_FILE="$HOME/.local/share/aivm/.ssh/id_ed25519"
export FASTAPI_DETOUR_NAMEKEY='{"ktp.first_name":"Gaoquan ","ktp.last_name":"Shi"}'  # any eligible key
export FASTAPI_DETOUR_APPENDWATCH_REPORT='"'"'/Volumes/home/aicode/aivm/home/ai/.aivm-control/appendwatch/appendwatch-tree.txt'"'"'
export FASTAPI_DETOUR_CODEX_SESSIONS_DIR='"'"'/home/ai/.codex/sessions'"'"'
pixi run -e detour-ai-augment python -m src.detours.detour_ai_augment.protected.src.backend.server --config "$CONFIG_AI_20261118" --new --yes
# INFO:__main__:Starting Backend: config=config_ai_augment_prod_20261118.json; ipc_only=False; new=True; resume=False
# INFO:__main__:Loading Backend configuration/resources: config_ai_augment_prod_20261118.json; verify_hashes=True
# INFO:src.detours.detour_ai_augment.src.backend.helpers.data_models.ai_augment_context:Loading researchers from read-only source DB: data/scisci_process_20261118.duckdb
# INFO:__main__:Backend configuration and source validated: 307 researchers
# INFO:__main__:Starting Backend HTTP API at 127.0.0.1:8612
# INFO:     Started server process [83281]
# INFO:     Waiting for application startup.
# INFO:__main__:Opening writable Backend Store: new=True
# INFO:src.detours.detour_ai_augment.protected.src.backend.helpers.data_models.store:Replaying 0 lines (0 bytes) into new detour DB
# INFO:src.detours.detour_ai_augment.protected.src.backend.helpers.data_models.store:Replay complete; accepted hash e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855 at line 0, byte 0
# INFO:src.detours.detour_ai_augment.protected.src.backend.helpers.data_models.store:Verifying replay log: stored hash e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855 at line 0 byte 0; config hash e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855; 0 bytes
# INFO:src.detours.detour_ai_augment.protected.src.backend.helpers.data_models.store:Verifying prefix: 0 lines, 0 bytes
# INFO:src.detours.detour_ai_augment.protected.src.backend.helpers.data_models.store:Prefix hash matches stored anchor
# INFO:src.detours.detour_ai_augment.protected.src.backend.helpers.data_models.store:DB/log ordinal and byte coverage verified: 0 lines, 0 bytes
# INFO:__main__:Writable Backend Store ready
# Dashboard IPC running on unix:///tmp/detour-manual-501.sock
# INFO:     Application startup complete.
# INFO:     Uvicorn running on http://127.0.0.1:8612 (Press CTRL+C to quit)
#
# Press CTRL+C to shut down the Backend
# ============ Update hash sum for replay log in config ====================
sha256sum ./data/ai_augment/replay_log.jsonl
# 09616a928d271c40546f459ae3a0205ec261e2d4be36b41cfc2b78ea28fdcbd0  ./data/ai_augment/replay_log.jsonl
# 
# Update the hash sum manually in `config_ai_augment_prod_20261118.json`.
# ============ Restart Backend as IPC-only ====================
pixi run -e detour-ai-augment python -m src.detours.detour_ai_augment.protected.src.backend.server --config "$CONFIG_AI_20261118" --ipc-only
# INFO:__main__:Starting Backend: config=config_ai_augment_prod_20261118.json; ipc_only=True; new=False; resume=False
# INFO:__main__:Loading Backend configuration/resources: config_ai_augment_prod_20261118.json; verify_hashes=True
# INFO:src.detours.detour_ai_augment.src.backend.helpers.data_models.ai_augment_context:Loading researchers from read-only source DB: data/scisci_process_20261118.duckdb
# INFO:__main__:Backend configuration and source validated: 307 researchers
# INFO:__main__:Opening read-only Backend Store
# INFO:src.detours.detour_ai_augment.protected.src.backend.helpers.data_models.store:Verifying replay log: stored hash e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855 at line 0 byte 0; config hash 09616a928d271c40546f459ae3a0205ec261e2d4be36b41cfc2b78ea28fdcbd0; 428 bytes
# INFO:src.detours.detour_ai_augment.protected.src.backend.helpers.data_models.store:Verifying prefix: 0 lines, 0 bytes
# INFO:src.detours.detour_ai_augment.protected.src.backend.helpers.data_models.store:Prefix hash matches stored anchor
# INFO:src.detours.detour_ai_augment.protected.src.backend.helpers.data_models.store:Verifying suffix line 1
# INFO:src.detours.detour_ai_augment.protected.src.backend.helpers.data_models.store:DB/log ordinal and byte coverage verified: 1 lines, 428 bytes
# INFO:__main__:Read-only Backend Store ready; starting query-only IPC
# Dashboard IPC running on unix:///tmp/detour-manual-501.sock

# Set up Control Centre for runs and Backend launches:
# ============ Initialize dashboard ====================
# In a second Terminal, on macOS, run Control Centre dashboard:
# Re-supply these env vars in the new terminal.
PWD_20261118="$HOME/2026-01-02_enrich_full_df_20261118"
CONFIG_AI_20261118="$PWD_20261118/config_ai_augment_prod_20261118.json"
export OPENALEX_API_KEY="$(pixi run python -c '
import os
from dotenv import dotenv_values
env_path = os.path.join(os.getenv("PIXI_PROJECT_ROOT"), ".env")
print(dotenv_values(env_path).get("OPENALEX_API_KEY", ""), end="")
')"
export FASTAPI_DETOUR_DASHBOARD_SOCKET="/tmp/detour-manual-$(id -u).sock"
export FASTAPI_DETOUR_AIVM_IDENTITY_FILE="$HOME/.local/share/aivm/.ssh/id_ed25519"
# Start a log and the dashboard:
LOG_DIR="$PWD_20261118/logs" && mkdir "$LOG_DIR"
dashboard_log="$LOG_DIR/dashboard_runs_20261118.log"
script -a "$dashboard_log" pixi run -e detour-ai-augment python -m src.detours.detour_ai_augment.src.control_centre.dashboard.ui --config "$CONFIG_AI_20261118"
# Script started, output file is /Users/anonymous/2026-01-02_enrich_full_df_20261118/logs/dashboard_runs_20261118.log
# [control-centre] Starting Dashboard with config /Users/anonymous/2026-01-02_enrich_full_df_20261118/config_ai_augment_prod_20261118.json
# [control-centre] persisted Dashboard state restored
# [control-centre] queue worker ready
# [control-centre] ready at http://127.0.0.1:8611
# ============ Hydrate dashboard from IPC-only Backend ====================
# Web browser: Chrome for macOS,
# Version 157.0.8103.79 (Official Build) (arm64)
# Open the dashboard UI in the browser, press Query IPC.
# Popup: Dashboard query snapshot replaced
# Status bar:
# Backend API: not checked
# IPC: available
# Lima/SSH: not checked
# Codex/auth: not checked
# Probed: not checked
# Total 307 · ground truth 207 · no ground truth 67 · ineligible 33 · ready 274 · queued 0 · running 0 · completed 0 · failed 0 · cancelled 0
# ============ Shut down IPC-only Backend ====================
# Important! In Terminal 1, press CTRL+C to shut down the Backend;
# else Control Centre dashboard queue processing will fail.
# Tail of the output after quitting:
# INFO:__main__:Read-only Backend Store ready; starting query-only IPC
# Dashboard IPC running on unix:///tmp/detour-manual-501.sock
# INFO:werkzeug:<local> - - [19/Nov/2026 12:49:17] "OPTIONS /query HTTP/1.1" 200 -
# INFO:__main__:Query IPC: reading wholesale Backend snapshot
# INFO:__main__:Query IPC snapshot ready: 307 researchers
# INFO:werkzeug:<local> - - [19/Nov/2026 12:49:17] "GET /query HTTP/1.1" 200 -
# ^CINFO:__main__:Query-only IPC stopped; read-only Backend Store closed cleanly
# AI_AUGMENT_BACKEND_STORE_CLOSED_CLEANLY
# INFO:__main__:Backend process lock released
# ============ Check Control Centre readiness ====================
# In dashboard UI, press Probe.
# Status bar after probing:
# Backend API: unavailable
# IPC: unavailable
# Lima/SSH: available
# Codex/auth: available
# Probed: 2026-11-19T17:51:27+00:00
# Total 307 · ground truth 207 · no ground truth 67 · ineligible 33 · ready 274 · queued 0 · running 0 · completed 0 · failed 0 · cancelled 0
#
# Both the Backend API and IPC must be unavailable to
# allow the dashboard to manage Backend launches.
# ============ Select and queue namekeys ====================
# The sorting order by default is by ktp.draw_number,
# ascending, which is exactly what we need.
#
# Queue the first 20 rows, in draw order,
# whose Cohort=no_ground_truth (use button
# Queue Run just below both tables).
#
# For this release batch (dashboard runs 20261118),
# this spanned the draw numbers from pilot.2 through 76,
# exclusive of those ineligible or with ground truth.
#
# After queueuing, status bar:
# Total 307 · ground truth 207 · no ground truth 67 · ineligible 33 · ready 254 · queued 20 · running 0 · completed 0 · failed 0 · cancelled 0

# ============================================
# IMPORTANT! Conduct this action outside of the
# production files so as not to confuse the current
# configuration; code may need to be updated to
# reflect updates in these files.
# For example, create a different clone of the repo -
# open a different terminal and run:
CLONE_PWD_20261118="/Volumes/home/aicode/2026-01-02_enrich_full_df"
cd "$CLONE_PWD_20261118" && git checkout aicode/staging
git show HEAD  # commit 7d5efdaa7b1175a237358ef57aeb2a01d9717a9c
map_clone="$CLONE_PWD_20261118/data/map_subset0_to_batch.csv"
sha256sum "$map_clone"
# 3d18ce34f51b34287f4e86f73eb7e2bc5bebcae93db6af1797f51e9c259e65fe  /Volumes/home/aicode/2026-01-02_enrich_full_df/data/map_subset0_to_batch.csv
# Manually mark the selected draws in `"$map_clone"`
# as `ktp.release_batch="dashboard runs 20261118"`.
sha256sum "$map_clone"
# 3e2ab20fc0f00c90809227a816eb6d01f4b995774594e870158e99cc43cd6482  /Volumes/home/aicode/2026-01-02_enrich_full_df/data/map_subset0_to_batch.csv
# Manually update the hash of `map_subset_0_to_batch`
# in the clone's AI augmentation detour config.
# ============================================

# If logged into Codex using a ChatGPT
# subscription, check available usage
# on chatgpt.com to ensure that it would
# be sufficient to support the runs.
#
# As a heuristic, from what I have observed
# so far during tests and 20261102 prod run,
# consumption is <1% per run, so require
# at least 25% remaining weekly usage
# on a Pro-USD100 plan, as of 2026-11-19
# (reserving for 5 additional runs
# as a contingency).
# 
# When it comes to timing, I observed
# <5 min per run on average, so require
# at least 2 hours of usage left.
#
# Output from my chatgpt.com UI:
#
# Usage source: Your Pro plan
# Weekly limit: 99%
# Resets in 6d 4h
#
# Therefore, this should be plenty
# to support this batch of 20 runs
# or slightly more if some namekeys
# need to be requeued and rerun.

# Press Start queue processing.
# Wait until all queued runs are completed.
# If some runs fail, investigate the reason
# and requeue them if appropriate.

# ============================================
# 2:18pm started, codex usage 99%
# ram usage 16.7GB of 24GB physical
# open are:
# vs code (1 window), chrome (3 tabs),
# activity monitor, finder, terminal (2 windows)

# ...mid runs, at 1 running, 10 completed:
# % diskutil apfs list | awk '
# /Capacity In Use By Volumes:/ {
#   for (i=1; i<NF; i++) if ($(i+1)=="B") used += $i
# }
# /Capacity Not Allocated:/ {
#   for (i=1; i<NF; i++) if ($(i+1)=="B") free += $i
# }
# END {
#   printf "Total: %.2f GiB\nUsed:  %.2f GiB\nFree:  %.2f GiB\n", (used+free)/1024^3, used/1024^3, free/1024^3
# }'
# Total: 460.43 GiB
# Used:  451.69 GiB
# Free:  8.75 GiB
# 3:31pm,queued 4 · running 1 · completed 15 · failed 0 · cancelled 0
# 4:02pm - done recently
# Codex usage: 96% left (sic!)
# ============================================

# After processing, status bar:
# Total 307 · ground truth 207 · no ground truth 67 · ineligible 33 · ready 254 · queued 0 · running 0 · completed 20 · failed 0 · cancelled 0
# Press Stop queue processing.

# Press Query IPC.
#
# Message:
# Dashboard query snapshot replaced
#
# Press CTRL+C to quit to quit the dashboard.

# Some artifacts:
# - 1354e83ce4ffe4eccca898e6ded7ac53937cf8d98768e66cb67cb3af369f9d10  /Users/anonymous/2026-01-02_enrich_full_df_20261118/logs/dashboard_runs_20261118.log
# - 8a91a5587adf7773cacb814b0dbd5002e9b930911fe15b64f84fb94fb258fbca  /Users/anonymous/2026-01-02_enrich_full_df_20261118/data/ai_augment/replay_log.jsonl

# Back up both of these securely.

# Create copy of replay log so as not to edit it
# and put its name and same hash sum in detour config.
# This is important because it would be spoiled by
# a new `/init` record.

# Export output artifacts:
pixi run -e detour-ai-augment python -m src.detours.detour_ai_augment.src.control_centre.dashboard.ui publish completed --config "$CONFIG_AI_20261118"
pixi run -e detour-ai-augment python -m src.detours.detour_ai_augment.src.control_centre.dashboard.ui markdown completed --config "$CONFIG_AI_20261118"
pixi run -e detour-ai-augment python -m src.detours.detour_ai_augment.src.control_centre.dashboard.ui spreadsheet completed martin --config "$CONFIG_AI_20261118"

# Create a backup of the detour database file, then
# rerun the full Backend launch command above.
#
# Success!
# ...
# re:Replaying line 374/375
# INFO:src.detours.detour_ai_augment.protected.src.backend.helpers.data_models.store:Replaying line 375/375
# INFO:src.detours.detour_ai_augment.protected.src.backend.helpers.data_models.store:Run outcome 01a1f599-893b-7482-90d5-78894da6f0f3: materialized 1 accepted sections
# INFO:src.detours.detour_ai_augment.protected.src.backend.helpers.data_models.store:Replay complete; accepted hash 8a91a5587adf7773cacb814b0dbd5002e9b930911fe15b64f84fb94fb258fbca at line 375, byte 3937162
# INFO:src.detours.detour_ai_augment.protected.src.backend.helpers.data_models.store:Verifying replay log: stored hash 8a91a5587adf7773cacb814b0dbd5002e9b930911fe15b64f84fb94fb258fbca at line 375 byte 3937162; config hash 8a91a5587adf7773cacb814b0dbd5002e9b930911fe15b64f84fb94fb258fbca; 3937162 bytes
# INFO:src.detours.detour_ai_augment.protected.src.backend.helpers.data_models.store:Verifying prefix: 375 lines, 3937162 bytes
# INFO:src.detours.detour_ai_augment.protected.src.backend.helpers.data_models.store:Prefix hash matches stored anchor
# INFO:src.detours.detour_ai_augment.protected.src.backend.helpers.data_models.store:DB/log ordinal and byte coverage verified: 375 lines, 3937162 bytes
# INFO:__main__:Writable Backend Store ready
# Dashboard IPC running on unix:///tmp/detour-manual-501.sock
# INFO:     Application startup complete.
# INFO:     Uvicorn running on http://127.0.0.1:8612 (Press CTRL+C to quit)

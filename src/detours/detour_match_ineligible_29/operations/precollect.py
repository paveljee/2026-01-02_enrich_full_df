import hashlib
import json
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

from src.detours.detour_ai_augment.src.backend.helpers.data_models.ai_augment_singular_outer_dict import (  # noqa: E501
    AiAugmentSingularOuterDict,
)
from src.helpers.outerdict_utils import serialize_outerdict_mask

from ..helpers import (
    card_rows,
    mask_row,
    read_json,
    sample_path,
    sample_targets,
    source_db,
    source_key,
    ssn_filename,
    write,
)
from ..helpers.vars import BASE, BLUEPRINT


def precollect(config_path: Path = BASE) -> None:
    config = read_json(config_path)
    db_path = sample_path(config) if config_path == BASE else Path(config["db_file"])
    print(f"Sample database: {db_path}")
    with source_db(db_path) as conn:
        chosen = sample_targets(conn, config).values()
    assert all(len(b.draw_numbers) == 1 for b in chosen), "Expected one draw per selected NameKey"

    ssn_counts = [(b, len(b.ssn_innerdicts)) for b in chosen]
    counts = Counter(min(n, 2) for _, n in ssn_counts)
    if len(chosen) != 29 or counts != {0: 3, 1: 6, 2: 20}:
        raise RuntimeError(f"Unexpected blueprint population: {len(chosen)}, {counts}")

    ordered = sorted(
        ssn_counts, key=lambda pair: (min(pair[1], 2), pair[1], pair[0].namekey.to_json_key())
    )
    result = {
        b.namekey.to_json_key(): [mask_row(source_key(row)) for row in card_rows(b)]
        for b, _ in ordered
    }

    write(BLUEPRINT, serialize_outerdict_mask(result))
    print("SSN ktp.filename:", json.dumps(ssn_filename(chosen)))
    print(f"Wrote {len(result)} NameKeys to {repr(str(BLUEPRINT))}.")

    # =========================================
    # Verification of Codex-generated Markdown.
    # Prior, the generated Markdown was copied
    # and pasted from Codex to a file by
    # a human, recorded in Stone Transparency
    # research software.  Please find that full
    # file at the end of the Pixi task.
    # According to Moti Mizrahi et al., LLMs
    # are "bullshit machines", and this task
    # checks against that.
    # Signed off: paveljee
    # =========================================

    gen_md_path = Path("tmp/29.md")
    # This will be used to reproduce the Markdown
    # table should all checks pass.
    # signed off: paveljee
    reproduced_md_path = Path("tmp/29-reproduced.md")

    if not gen_md_path.exists():
        print("Generated Markdown file does not exist - skipping the check.")
        return
    lines = gen_md_path.read_text(encoding="utf-8").splitlines()

    # Generated Markdown was sloppy in the sense that
    # it did not figure out to order the rest properly.
    # Therefore need the sloppy order here.
    # signed off: paveljee
    gen_ordered = sorted(
        ssn_counts, key=lambda pair: (min(pair[1], 2), pair[0].namekey.to_json_key())
    )

    MARKDOWN_HEADER = (
        "| Order | Exact DB NameKey | Draw | SSN count |",
        "|---|---|---:|---:|",
    )

    def markdown_row_values(
        b: AiAugmentSingularOuterDict, ssn_count: int,
    ) -> tuple[str, str, str, str]:
        return (
            "None" if ssn_count == 0 else "One; XLSX review" if ssn_count == 1 else "Multiple",
            f"{b.namekey.first_name} {b.namekey.last_name}".replace("  ", "␠ "),
            b.draw_numbers[0],
            str(ssn_count),
        )

    expected_rows = [markdown_row_values(b, ssn_count) for b, ssn_count in gen_ordered]

    if tuple(lines[:2]) != MARKDOWN_HEADER:
        raise RuntimeError("Unexpected table header in generated Markdown")
    actual_rows = []
    for line in lines[2:]:
        if not line.strip():
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) != 4:
            raise RuntimeError(f"Invalid generated Markdown row: {line}")
        actual_rows.append(tuple(cells))
    if len(actual_rows) != len(expected_rows):
        raise RuntimeError(
            f"Generated Markdown has {len(actual_rows)} rows; expected {len(expected_rows)}"
        )
    for number, (actual, expected) in enumerate(zip(actual_rows, expected_rows, strict=True), 1):
        if actual != expected:
            raise RuntimeError(f"Generated Markdown row {number}: {actual!r} != {expected!r}")

    print(f"Successfully verified AI-generated Markdown table at {repr(str(gen_md_path))}.")

    def render_markdown(rows: Iterable[tuple[AiAugmentSingularOuterDict, int]]) -> str:
        rendered = list(MARKDOWN_HEADER)
        for b, ssn_count in rows:
            order, name, draw, count = markdown_row_values(b, ssn_count)
            rendered.append(f"| {order} | {name} | {draw} | {count} |")
        return "\n".join(rendered) + "\n"

    original_hash = hashlib.sha256(gen_md_path.read_bytes()).hexdigest()
    reproduced_hash = hashlib.sha256(render_markdown(gen_ordered).encode("utf-8")).hexdigest()
    assert reproduced_hash == original_hash, (
        f"Markdown SHA-256 mismatch: {reproduced_hash} != {original_hash}"
    )
    print(f"Reproduced Markdown; hashes match: {reproduced_hash}.")
    reproduced_md_path.write_bytes(
        render_markdown(ordered).encode("utf-8")
    )
    print(f"Reordered and saved reproduced Markdown to {repr(str(reproduced_md_path))}.")

# The Codex-generated Markdown file; expected
# SHA256 hash sum (with a trailing newline):
# a58da805937eae3df25d2a1b75b0322c361d102c69277898f1242212c2ce48b3
#
# \\`\\`\\`markdown
# | Order | Exact DB NameKey | Draw | SSN count |
# |---|---|---:|---:|
# | None | Baerbel-Maria Kurth | 257 | 0 |
# | None | Huaiyu Y Mi | 150 | 0 |
# | None | Rasmus Nielsenlo | 175 | 0 |
# | One; XLSX review | Andrew P Morris | 1 | 1 |
# | One; XLSX review | Anne M. Fagan | 190 | 1 |
# | One; XLSX review | Athanasios Vasilakos | 250 | 1 |
# | One; XLSX review | Nicholas C. Turner | pilot.8 | 1 |
# | One; XLSX review | Simon␠ White | 168 | 1 |
# | One; XLSX review | Theo Bestebroer | 212 | 1 |
# | Multiple | Bin Gao | pilot.1 | 21 |
# | Multiple | Fei Wang | 90 | 172 |
# | Multiple | Hao Wang | 231 | 291 |
# | Multiple | Hidenori Arai | pilot.5 | 2 |
# | Multiple | Jun Wang | 78 | 277 |
# | Multiple | Luis Martinez | 47 | 29 |
# | Multiple | Mark A. Bradford | pilot.6 | 2 |
# | Multiple | Michael T. Heneka | 98 | 3 |
# | Multiple | Mingxian Liu | 276 | 2 |
# | Multiple | Paul Allen | 286 | 9 |
# | Multiple | Peng Wang | 101 | 237 |
# | Multiple | Qian Chen | 267 | 104 |
# | Multiple | Qiao Zhang | 15 | 23 |
# | Multiple | Wei Gong | 153 | 27 |
# | Multiple | Wei Lu | 238 | 107 |
# | Multiple | Ye Wang | 3 | 67 |
# | Multiple | Yong-Sheng Hu | 92 | 10 |
# | Multiple | Yu Wang | 48 | 346 |
# | Multiple | Yuen Wu | 288 | 2 |
# | Multiple | Yulin Chen | 244 | 18 |
# \\`\\`\\`

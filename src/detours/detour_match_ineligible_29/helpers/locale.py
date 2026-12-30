from typing import Final

from src.helpers.data_models.sourcekey import FragmentType
from src.helpers.vars import KTP_FILENAME_COL

from .vars import Operation


class Locale:
    # Runner
    OPERATION_HELP: Final = (
        f"Run one operation. By default run all operations except {Operation.REPORT}."
    )
    CONFIG_HELP: Final = "AI Augment JSON configuration (required)."
    CONFIG_REQUIRED: Final = "--config is required"
    MODE_REQUIRED: Final = "Specify exactly one of --regression and --reproducible"
    NEW_HELP: Final = f"Start fresh. Required except for {Operation.REPORT}, which rejects it."
    YES_HELP: Final = "Confirm all operations, including OpenAlex requests and mask approval."
    NON_INTERACTIVE_HELP: Final = "Never prompt for input. Requires --yes."
    REGRESSION_HELP: Final = "Verify the November databases."
    REPRODUCIBLE_HELP: Final = "Use rebuilt databases."
    DONOR_DB_HELP: Final = f"All-mode3 DB for reproducible {Operation.REPORT}."
    RESUME_UNSUPPORTED: Final = (
        "--resume and --continue are not supported. Run an operation separately."
    )
    REPORT_NEW_UNSUPPORTED: Final = f"{Operation.REPORT} does not support --new"
    NEW_REQUIRED: Final = "--new is required"
    YES_REQUIRED: Final = "--non-interactive requires --yes"
    DONOR_DB_REQUIRED: Final = f"{Operation.REPORT} --reproducible requires --donor-db"
    DONOR_DB_UNSUPPORTED: Final = f"--donor-db is only used by {Operation.REPORT} --reproducible"
    CONTINUE_PROMPT: Final = "Continue to next operation? [y/N]\n> "
    RUNNING_TEMPLATE: Final = "Running operation: {operation}"
    COLLECT_REQUIRED: Final = f"Run {Operation.COLLECT} first"
    DRAFT_TEMPLATE: Final = "Draft: {path}. Freeze uses the configured manual mask."

    # Resources and databases
    HASH_MISMATCH_TEMPLATE: Final = "SHA-256 mismatch: {path}"
    DUPLICATE_JSON_KEY_TEMPLATE: Final = "Duplicate JSON key in {path}"
    REGISTERED_TEMPLATE: Final = "Registered {path}: {digest}"
    SAMPLE_DB_TEMPLATE: Final = "Sample database: {path}"
    VERIFIED_SAMPLE_DB_TEMPLATE: Final = "Verified sample database: {path}"
    DONOR_PROMPT: Final = (
        "Reading the all-mode3 donor database with DuckDB defaults may use substantial "
        "memory and CPU. Proceed? [y/N] "
    )
    DONOR_CANCELLED: Final = "Cancelled before opening the all-mode3 donor database"
    MASK_NAMEKEYS_INVALID: Final = "Mask must contain exactly the 29 original NameKeys"

    # Precollect
    SINGLE_DRAW_REQUIRED: Final = "Expected one draw per selected NameKey"
    BLUEPRINT_POPULATION_TEMPLATE: Final = "Unexpected blueprint population: {count}, {counts}"
    SSN_FILENAME_TEMPLATE: Final = f"SSN {KTP_FILENAME_COL}: {{filename}}"
    BLUEPRINT_WRITTEN_TEMPLATE: Final = "Wrote {count} NameKeys to {path!r}."
    MARKDOWN_MISSING: Final = "Generated Markdown file does not exist - skipping the check."
    MARKDOWN_HEADER_INVALID: Final = "Unexpected table header in generated Markdown"
    MARKDOWN_ROW_INVALID_TEMPLATE: Final = "Invalid generated Markdown row: {line}"
    MARKDOWN_ROW_COUNT_TEMPLATE: Final = "Generated Markdown has {actual} rows; expected {expected}"
    MARKDOWN_ROW_MISMATCH_TEMPLATE: Final = (
        "Generated Markdown row {number}: {actual!r} != {expected!r}"
    )
    MARKDOWN_VERIFIED_TEMPLATE: Final = (
        "Successfully verified AI-generated Markdown table at {path!r}."
    )
    MARKDOWN_HASH_MISMATCH_TEMPLATE: Final = "Markdown SHA-256 mismatch: {actual} != {expected}"
    MARKDOWN_REPRODUCED_TEMPLATE: Final = "Reproduced Markdown; hashes match: {digest}."
    MARKDOWN_SAVED_TEMPLATE: Final = "Reordered and saved reproduced Markdown to {path!r}."

    # Collect
    POPULATION_INVALID: Final = "Unexpected population or missing targets"
    COHORT_INVALID: Final = "Unexpected review-of-29 cohort"
    HTTP_RECORD_INVALID: Final = "Unexpected HTTP record"
    HTTP_STATUS_TEMPLATE: Final = f"OpenAlex HTTP {{status}}; resume {Operation.COLLECT} later"
    AUTHOR_RESULT_INVALID: Final = "Malformed OpenAlex author result"
    QUERY_INVALID_TEMPLATE: Final = "Unexpected or duplicate query or incomplete line {number}"
    EXACT_NAMES_TEMPLATE: Final = "Exact NameKeys: {count:,}"
    JOINED_NAMES_TEMPLATE: Final = "Distinct joined names: {count:,} ({merged:,} merged by joining)"
    SEARCHES_TEMPLATE: Final = (
        "Distinct searches after trimming outer whitespace: {count:,} ({merged:,} more merged)"
    )
    REUSABLE_TEMPLATE: Final = "Reusable in this population log: {cached:,}; new searches: {new:,}"
    COLLECTION_INCOMPLETE: Final = "Collection incomplete"
    SEARCH_PROMPT: Final = "Proceed with these OpenAlex searches? [y/N] "
    SEARCH_CANCELLED: Final = "Cancelled before any OpenAlex requests"
    SEARCH_FAILED_TEMPLATE: Final = f"{{error}} fetching {{key}}; resume {Operation.COLLECT}"
    SEARCH_PROGRESS_TEMPLATE: Final = "{done}/{total} {key}: {author}"
    SEARCH_SUMMARY_TEMPLATE: Final = (
        "{fetched} fetched; {reused} reused; {empty} empty; 0 outstanding"
    )

    # Draft
    INVALID_MASK_TEMPLATE: Final = "Invalid mask: {key}"
    MANUAL_EXCEPTION_TEMPLATE: Final = "Manual exception: {key} {author} OpenAlex: {suggestion}"
    NO_SUGGESTION_TEMPLATE: Final = "No SSN suggestion: {key}"
    SUGGESTION_ABSENT_TEMPLATE: Final = "Suggested ID absent from mask: {key} {suggestion}"

    # Freeze
    SEPARATE_LOG_REQUIRED: Final = "The 29 must use a separate work-title log"
    TITLE_LOG_HASH_TEMPLATE: Final = "{key} SHA-256 for {path}: {digest}"
    TITLE_SOURCE_TEMPLATE: Final = "parquet ({parquet}) supplemented by JSONL ({log})"
    TAGGED_MESSAGE_TEMPLATE: Final = "[{tag}] {message}"
    AUTHOR_RECORDS_INVALID_TEMPLATE: Final = "Missing or ambiguous author records: {ids}"
    XLSX_RECORDS_INVALID_TEMPLATE: Final = "Missing or ambiguous XLSX records: {keys}"
    AMBIGUOUS_SOURCE_TEMPLATE: Final = "Ambiguous source: {namekey} {key}"
    MISSING_PAIRS_TEMPLATE: Final = (
        "NameKey–SourceKey pairs not resolved against sampled cards in {path}"
    )
    MISSING_PAIR_TEMPLATE: Final = "{namekey} {key}"
    RETRIEVAL_UNSUPPORTED: Final = (
        f"Only XLSX {FragmentType.EXCEL_ROW.value} and SSN {FragmentType.AUTHOR_ID.value} "
        "SourceKeys can be retrieved"
    )
    SSN_SOURCE_INVALID: Final = (
        f"Only SSN {FragmentType.AUTHOR_ID.value} SourceKeys from the sampled Parquets "
        "can be retrieved"
    )
    XLSX_SOURCE_TEMPLATE: Final = "the sample database population using {function}()"
    SSN_SOURCE_TEMPLATE: Final = "the original SSN v2 Parquets using {function}()"
    RETRIEVAL_CANCELLED: Final = "Cancelled before retrieval"
    XLSX_RETRIEVED_TEMPLATE: Final = "Retrieved {count} XLSX InnerDicts for {pairs} missing pairs"
    SSN_RETRIEVED_TEMPLATE: Final = "Retrieved {count} SSN InnerDicts for {pairs} missing pairs"
    SOURCE_ORDER_INVALID_TEMPLATE: Final = "Cannot reproduce ordered SourceKeys: {key}"
    DRAW_MISMATCH_TEMPLATE: Final = "Draw mismatch for {key}: {expected} -> {actual}"
    RESOLVED_TEMPLATE: Final = "{draw} {key} {category} resolved {count} SourceKeys"
    MASK_COUNTS_TEMPLATE: Final = "{names} NameKeys; {sources} SourceKeys"
    MASK_PROMPT: Final = "Has the manual OuterDict mask been reviewed and finalized? [y/N] "
    MASK_CANCELLED: Final = "Cancelled before opening the sample database"
    FROZEN_TEMPLATE: Final = "Froze {count} researchers in {path}; SHA-256: {digest}"

    @staticmethod
    def retrieval_prompt(sources: list[str]) -> str:
        return f"Attempt resolution against {' and '.join(sources)}? [y/N] "

    @staticmethod
    def release_queue(draws: list[str]) -> str:
        return f"Release queue: {', '.join(draws)}"

    # Report
    TABLE_KEYS_INVALID_TEMPLATE: Final = "Missing or duplicate {table} keys"
    DONOR_INVALID_TEMPLATE: Final = "Unexpected donor: {counts}"
    REGISTRY_MISMATCH_TEMPLATE: Final = "Unexpected resource differences: {different}"
    REGISTRY_DIFFERENCES_TEMPLATE: Final = "Source/donor resource differences: {different}"
    DONOR_INCOMPLETE: Final = "Incomplete all-mode3 population"
    LINEAGE_MISMATCH: Final = "Population or sample lineage mismatch"
    XLSX_COVERAGE_TEMPLATE: Final = "XLSX coverage: {alias}"
    XLSX_CONFLICT_TEMPLATE: Final = "Conflicting XLSX source: {file}, {number}"
    UNRESOLVED_TEMPLATE: Final = "Unresolved: {key} {author}"
    AMBIGUOUS_SSN_TEMPLATE: Final = "Ambiguous SSN evidence: {key}, {author}"
    VETTED_ID_OVERWRITTEN: Final = "Vetted ID overwritten"
    CONFLICTING_TARGETS: Final = "Conflicting targets share an author ID; review the draft"
    REPORT_TEMPLATE: Final = "{count}/29 resolved; draft: {draft}; report: {report}"
    REVIEW_REPORT: Final = "Review the report and draft. After any draft edits rerun report."

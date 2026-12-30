"""Read-only, source-level comparison. Run from the repository root with Python 3.14.
Default: the Git index vs 52da7ec. An optional argument is a committed candidate.
No application imports, DBs, network, log files, or detour execution.

Claim: single-operation data transformation, not CLI, timing, stdout or input admission.
Compare trees, not unparsed text. Input-adapter rewrites are conditional equations,
not claims about unobserved files. Compare SQL before any rewriting, including arguments.
"""
import ast
import difflib
import hashlib
import json
import string
import subprocess
import sys
import textwrap
from copy import deepcopy
from pathlib import Path
from random import Random

if not __debug__:
    raise SystemExit("Do not use -O")
BASE = "52da7ec2a9f93055c5f20bfd42a243e5a6aadb19"
M = "src/detours/detour_match_ineligible_29/"
A = "src/detours/detour_ai_augment/"
BACKEND = A + "protected/src/backend/"
PATCH = BACKEND + "patch_ineligible_29.py"
AI_CONTEXT = A + "src/backend/helpers/data_models/ai_augment_context.py"
CARD_MODEL = AI_CONTEXT.replace("ai_augment_context.py", "ai_augment_singular_outer_dict.py")
OLD_AI = "config_ai_augment_prod_20261125.json"
REPL = "config.repl.json"
FILES = {
    "backend": PATCH, "helpers": M + "helpers/__init__.py", "vars": M + "helpers/vars.py",
    "locale": M + "helpers/locale.py", "runner": M + "__main__.py", "legacy": M + "review_of_29.py",
    **{k: M + f"operations/{k}.py" for k in ("precollect", "collect", "draft", "freeze", "report")},
}


def git(*args):
    return subprocess.check_output(("git", "--no-optional-locks", *args))


CANDIDATE = ""
if sys.argv[1:]:
    CANDIDATE = git("rev-parse", "--verify", sys.argv[1] + "^{commit}").decode().strip()


def snapshot():
    refs = [BASE, CANDIDATE] if CANDIDATE else ["--cached", BASE]
    changes = git("diff", *refs, "--no-renames", "--name-only", "--", "src/*.py",
                  "pyproject.toml", "pixi.lock", "config*.json").decode().splitlines()
    assert {p for p in changes if "/tests/" not in p} == set(FILES.values()), changes
    return {k: git("rev-parse", f"{CANDIDATE}:{p}").decode().strip() for k, p in FILES.items()}


blobs = snapshot()
print("Base", BASE, "vs", CANDIDATE or "index", "current HEAD",
      git("rev-parse", "HEAD").decode().strip())
for label, oid in blobs.items():
    print(oid, FILES[label])


def tree(rev, path):
    return ast.parse(git("show", f"{rev}:{path}"), filename=path)


def block(body):
    if isinstance(body, str):
        return ast.parse(textwrap.dedent(body))
    return ast.Module(body=body, type_ignores=[]) if isinstance(body, list) else body


def equal(a, b, label=""):
    a, b = block(a), block(b)
    if not ast.compare(a, b):
        diff = difflib.unified_diff(ast.unparse(a).splitlines(), ast.unparse(b).splitlines(), n=2)
        raise AssertionError(label + "\n" + "\n".join(diff))
    if label:
        print("PASS", label, hashlib.sha256(ast.dump(a).encode()).hexdigest()[:20])


def splice(body, old, new=""):
    """Replace exactly one contiguous, explicitly specified statement sequence."""
    a, b = block(old).body, block(new).body
    sites = [i for i in range(len(body)) if ast.compare(block(body[i:i + len(a)]), block(a))]
    assert len(sites) == 1, (ast.unparse(block(a)), sites)
    body[sites[0]:sites[0] + len(a)] = deepcopy(b)


def sub(node, old, new, n=1):
    a, b = [ast.parse(s, mode="eval").body for s in (old, new)]

    class Replace(ast.NodeTransformer):
        hits = 0

        def visit(self, x):
            if ast.compare(x, a):
                self.hits += 1
                return deepcopy(b)
            return super().visit(x)

    r = Replace()
    r.visit(node)
    assert r.hits == n, (old, r.hits, n)


def named(t, name):
    result, = [s for s in t.body if getattr(s, "name", None) == name]
    return result


def fields(t):
    return {s.target.id if isinstance(s, ast.AnnAssign) else s.targets[0].id: s.value
            for s in t.body if isinstance(s, (ast.AnnAssign, ast.Assign))}


def functions(t):
    return {s.name: s for s in t.body if isinstance(s, ast.FunctionDef)}


def no_doc(t):
    if ast.get_docstring(t) is not None:
        t.body.pop(0)
    return t


old = {k: tree(BASE, p) for k, p in FILES.items() if k != "locale"}
new = {k: ast.parse(git("cat-file", "blob", oid), filename=FILES[k]) for k, oid in blobs.items()}
for k, t in new.items():
    compile(t, FILES[k], "exec")  # compile only; never execute

# Pinned source dependencies and name resolution. Verify common imports bind the
# same symbols, including relative imports. Inspect the added context bindings.


def bindings(t):
    result = {}
    for s in t.body:
        if isinstance(s, (ast.Import, ast.ImportFrom)):
            prefix = "." * s.level + s.module + "." if isinstance(s, ast.ImportFrom) else ""
            for alias in s.names:
                key = alias.asname or alias.name
                assert key not in result
                result[key] = prefix + alias.name
    return result


for k in old:
    x, y = bindings(old[k]), bindings(new[k])
    for name in x.keys() & y.keys():
        assert x[name] == y[name], (k, name)
    if y.keys() - x.keys():
        print("Added bindings", k, sorted(y.keys() - x.keys()))
    if "Locale" in y and "Locale" not in x:
        base = {"helpers": ".", "runner": ".helpers."}.get(k, "..helpers.")
        assert y["Locale"] == base + "locale.Locale"
for key in ("openalex_author_search_log_path", "openalex_paper_title_log_path"):
    assert bindings(new["helpers"])[key] == "src.helpers.openalex." + key
parquet = "OPENALEX_PAPER_TITLE_PARQUET_FILENAME"
assert bindings(new["helpers"])[parquet] == bindings(old["report"])[parquet]
path_key = "RESOURCE_PATH_KEY"
assert bindings(new["collect"])[path_key] == bindings(old["helpers"])[path_key]
for k in ("helpers", "runner", "legacy"):
    assert bindings(new[k])["AiAugmentDetourConfig"] == (
        "src.detours.detour_ai_augment.protected.src.backend.helpers."
        "data_models.ai_augment_config.AiAugmentDetourConfig"
    )
for name in ("RegressionContext", "ReproducibleContext"):
    assert bindings(new["runner"])[name] == ".helpers." + name
for name in ("CONFIG_MODE3_HASH", "DONOR", "MODE3"):
    assert bindings(new["helpers"])[name] == ".vars." + name
assert bindings(new["vars"])["StrEnum"] == "enum.StrEnum"
assert bindings(new["vars"])["auto"] == "enum.auto"
assert bindings(new["runner"])["Operation"] == ".helpers.vars.Operation"
assert bindings(new["collect"])["Operation"] == "..helpers.vars.Operation"

# Raw full-tree checks independent of normalization, also covering nested SQL.
no_doc(named(old["backend"], "_apply_checked_replacements"))
no_doc(named(new["backend"], "_apply_checked_replacements"))
equal(old["backend"], new["backend"], "Backend entire module except one docstring")


def queries(modules):
    return [ast.Expr(value=c) for k in sorted(modules) for c in ast.walk(modules[k])
            if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute)
            and c.func.attr in {"execute", "executemany"}]


q = queries(old)
equal(q, queries(new), f"all {len(q)} unmodified DuckDB call ASTs with parameters")
for k in ("SAMPLES_SQL", "REGISTRY_SQL"):
    equal(fields(old["vars"])[k], fields(new["vars"])[k], k)
for k in ("helpers", "vars", "precollect", "collect", "draft", "freeze", "report"):
    for t in (old[k], new[k]):
        t.body = [s for s in t.body if not isinstance(s, (ast.Import, ast.ImportFrom))]
tags = ("precollect", "collect", "draft", "freeze", "report")
members = "".join(f"    {t.upper()} = auto()\n" for t in tags)
splice(new["vars"].body, "class Operation(StrEnum):\n" + members)
splice(old["vars"].body, f"BASE = Path('{OLD_AI}')\nREPL = Path('{REPL}')")
equal(old["vars"], new["vars"], "shared paths, pins, resource keys, constants and SQL")

# Expand Locale constants, named format fields and the two short static methods.
# Match all arguments, their order, conversions and format specs, not example values.
loc = named(new["locale"], "Locale")
literals = {"Operation." + t.upper(): t for t in tags}
source_fields = fields(tree(BASE, "src/helpers/vars.py"))
literals["KTP_FILENAME_COL"] = ast.literal_eval(source_fields["KTP_FILENAME_COL"])
frag = named(tree(BASE, "src/helpers/data_models/sourcekey.py"), "FragmentType")
for k in ("AUTHOR_ID", "EXCEL_ROW"):
    literals[f"FragmentType.{k}.value"] = ast.literal_eval(fields(frag)[k])


def literal(x):
    if isinstance(x, ast.JoinedStr):
        return "".join(literal(p) for p in x.values)
    if isinstance(x, ast.FormattedValue):
        assert x.conversion == -1 and not x.format_spec
        return literals[ast.unparse(x.value)]
    return ast.literal_eval(x)


messages = {k: literal(v) for k, v in fields(loc).items()}
equal(functions(loc)["retrieval_prompt"], block("""
    @staticmethod
    def retrieval_prompt(sources: list[str]) -> str:
        return f"Attempt resolution against {' and '.join(sources)}? [y/N] "
""").body[0])
equal(functions(loc)["release_queue"], block("""
    @staticmethod
    def release_queue(draws: list[str]) -> str:
        return f"Release queue: {', '.join(draws)}"
""").body[0])


def join(parts):
    result = []
    for p in parts:
        if isinstance(p, ast.Constant) and result and isinstance(result[-1], ast.Constant):
            result[-1] = ast.Constant(result[-1].value + p.value)
        else:
            result.append(p)
    if len(result) == 1 and isinstance(result[0], ast.Constant):
        return result[0]
    return ast.JoinedStr(values=result)


class Expand(ast.NodeTransformer):
    def visit_Name(self, x):
        if x.id in {"SourceKeyMask", "_SourceKey"}:
            x.id = "MaskSourceKey"
        return x

    def visit_Attribute(self, x):
        if isinstance(x.value, ast.Name) and x.value.id == "Locale":
            return ast.Constant(messages[x.attr])
        return self.generic_visit(x)

    def visit_Call(self, x):
        if (isinstance(x.func, ast.Attribute) and x.func.attr == "format"
                and isinstance(x.func.value, ast.Attribute)
                and ast.unparse(x.func.value.value) == "Locale"):
            assert not x.args
            parts, names = [], []
            for text, key, spec, conv in string.Formatter().parse(messages[x.func.value.attr]):
                if text:
                    parts.append(ast.Constant(text))
                if key is not None:
                    v = x.keywords[len(names)].value
                    names.append(key)
                    if ast.unparse(v) in ("_xlsx_innerdicts_by_source_key.__name__",
                                           "_ssn_innerdicts_by_author_id.__name__"):
                        fn = named(new["freeze"], v.value.id)
                        assert not fn.decorator_list
                        parts.append(ast.Constant(fn.name))
                    else:
                        fmt = ast.JoinedStr(values=[ast.Constant(spec)]) if spec else None
                        parts.append(ast.FormattedValue(v, ord(conv) if conv else -1, fmt))
            assert names == [kw.arg for kw in x.keywords]
            return join(parts)
        if ast.unparse(x.func) in ("Locale.release_queue", "Locale.retrieval_prompt"):
            f = functions(loc)[x.func.attr]
            assert len(x.args) == 1 and not x.keywords
            ret = deepcopy(f.body[0].value)
            sub(ret, f.args.args[0].arg, ast.unparse(x.args[0]))
            return ret
        self.generic_visit(x)
        if ast.unparse(x.func) == "print" and len(x.args) > 1:
            parts = []
            for v in x.args:
                if parts:
                    parts.append(ast.Constant(" "))
                if isinstance(v, ast.JoinedStr):
                    parts.extend(v.values)
                elif isinstance(v, ast.Constant):
                    parts.append(v)
                else:
                    parts.append(ast.FormattedValue(v, -1, None))
            x.args = [join(parts)]
        return x

    def visit_FormattedValue(self, x):
        if isinstance(x.value, ast.Call) and ast.unparse(x.value.func) == "repr":
            assert x.conversion == -1 and not x.format_spec
            assert len(x.value.args) == 1 and not x.value.keywords
            x.value, x.conversion = x.value.args[0], ord("r")
        return self.generic_visit(x)


for side in (old, new):
    for k in ("helpers", *tags):
        Expand().visit(side[k])

# Compare the concrete context adapters with the prior inline operations.
# C denotes the validated combined configuration. These equations require:
#   C.db_file, seed and map = BASE; consumed metadata and ssn_hit = REPL;
#   if registered, the population log path denotes LOG; verification succeeds.
# A prompt means the same answer (no --yes, or all confirmations accepted).
h = new["helpers"]
classes = ("MatchIneligibleContext", "RegressionContext", "ReproducibleContext")
ctx, reg, repro = [named(h, k) for k in classes]
for c in (ctx, reg, repro):
    no_doc(c)
equal(ctx.body, """
    config: AiAugmentDetourConfig
    auto_confirm: bool = False
    expected_differing_resources: ClassVar[frozenset[str]] = frozenset()
    def confirm(self, prompt: str) -> bool:
        return self.auto_confirm or input(prompt).strip().lower() == "y"
    @property
    def sample_path(self) -> Path:
        return self.config.db_file
    def sample_db(self) -> duckdb.DuckDBPyConnection:
        print(f"Sample database: {self.sample_path}")
        return source_db(self.sample_path)
    @abstractmethod
    def donor_db(self) -> duckdb.DuckDBPyConnection: ...
    def _confirm_donor(self) -> None:
        if not self.confirm(
            "Reading the all-mode3 donor database with DuckDB defaults may use substantial "
            "memory and CPU. Proceed? [y/N] "
        ):
            raise SystemExit("Cancelled before opening the all-mode3 donor database")
""", "context confirmation and on-demand access")
equal(reg, block("""
    @final
    class RegressionContext(MatchIneligibleContext):
        expected_differing_resources: ClassVar[frozenset[str]] = frozenset({
            openalex_author_search_log_path().name, openalex_paper_title_log_path().name,
            OPENALEX_PAPER_TITLE_PARQUET_FILENAME})
        @property
        def sample_path(self) -> Path:
            return HOST / self.config.db_file
        def sample_db(self) -> duckdb.DuckDBPyConnection:
            path = verify(self.sample_path, SOURCE)
            print(f"Verified sample database: {path}")
            return source_db(path)
        def donor_db(self) -> duckdb.DuckDBPyConnection:
            source = read_json(verify(MODE3, CONFIG_MODE3_HASH))
            self._confirm_donor()
            return source_db(verify(Path(source["db_file"]), DONOR), _DUCKDB_CONFIG)
""").body[0], "regression database paths, checks, opening order and donor policy")
assert [ast.unparse(b) for b in ctx.bases] == ["FrozenStrictModel", "ABC"]
assert not ctx.keywords and not ctx.decorator_list
for c in (ctx, reg, repro):
    h.body.remove(c)
splice(h.body, "IntendedContext: TypeAlias = RegressionContext | ReproducibleContext")
for t in (h, old["report"]):
    splice(t.body, "_DUCKDB_CONFIG: dict[str, Any] = {}")
splice(old["helpers"].body, """
    def sample_path(config: Mapping[str, Any]) -> Path:
        return verify(HOST / config['db_file'], SOURCE)
""")
for side in (old, new):
    t = side["helpers"]
    assert isinstance(t.body[-1], ast.Assign) and ast.unparse(t.body[-1].targets[0]) == "__all__"
    extras = {"MaskSourceKey", "sample_path"} if side is old else {
        "SourceKeyMask", "MatchIneligibleContext", "RegressionContext",
        "ReproducibleContext", "IntendedContext",
    }
    assert set(ast.literal_eval(t.body[-1].value)) == set(functions(t)) | extras
    t.body.pop()
sample = named(h, "sample_targets")
sub(sample, "AiAugmentDetourConfig", "Mapping[str, Any]")
sub(sample, "config.sample_seed", "config['sample_seed']")
splice(sample.body, "batches = _load_release_batches(Path(config.release_map))", """
    resource = config["files_config"][MAP_SUBSET_0_TO_BATCH_KEY]
    batches = _load_release_batches(
        verify(Path(resource[RESOURCE_PATH_KEY]), resource[RESOURCE_SHA256_KEY])
    )
""")
equal(old["helpers"], h, "shared helpers, projection and release batches under config relation")


def signature(fn, before, after=""):
    args = ast.parse(f"def f({before}): pass").body[0].args
    equal(fn.args, args)
    fn.args = ast.parse(f"def f({after}): pass").body[0].args


def remove_kw(fn, name="context", kind="MatchIneligibleContext"):
    a = fn.args
    assert a.kw_defaults == [None] and len(a.kwonlyargs) == 1
    assert ast.unparse(a.kwonlyargs[0]) == f"{name}: {kind}"
    a.kwonlyargs, a.kw_defaults = [], []


p = named(new["precollect"], "precollect")
signature(p, "context: MatchIneligibleContext", "config_path: Path = BASE")
# precollect() uses BASE. The separate legacy launcher is not this invocation.
splice(named(old["precollect"], "precollect").body, """
    config = read_json(config_path)
    db_path = sample_path(config) if config_path == BASE else Path(config["db_file"])
    print(f"Sample database: {db_path}")
""", "db_path = sample_path(config)")
p.body[:0] = block("db_path = sample_path(config)").body
sub(p, "context.sample_db()", "source_db(db_path)")
sub(p, "context.config", "config")

s = named(new["collect"], "sample_inputs")
signature(s, "context: MatchIneligibleContext", "config: Mapping[str, Any]")
sub(s, "context.sample_db()", "source_db(sample_path(config))")
sub(s, "context.config", "config")
s = named(new["collect"], "searches")
signature(s, "keys: Collection[str], collect: bool, log_path: Path = LOG, "
          "*, context: MatchIneligibleContext",
          "keys: Collection[str], collect: bool")
sub(s, "log_path", "LOG", 3)
sub(s, 'not context.confirm("Proceed with these OpenAlex searches? [y/N] ")',
    'input("Proceed with these OpenAlex searches? [y/N] ").strip().lower() != "y"')
s = named(new["collect"], "collect")
signature(s, "operation: Operation, context: MatchIneligibleContext", "operation: str")
splice(s.body, """
    files = context.config.files_config
    targets, population, sample, registry = sample_inputs(context)
    log_path = LOG
    if LOG_KEY in files:
        entry = files[LOG_KEY]
        log_path = Path(entry[RESOURCE_PATH_KEY])
        verify(log_path, entry[RESOURCE_SHA256_KEY])
""", """
    config = read_json(BASE)
    files: dict[str, dict[str, str]] = read_json(REPL)["files_config"]
    targets, population, sample, registry = sample_inputs(config)
    if LOG_KEY in files:
        verify(LOG, files[LOG_KEY][RESOURCE_SHA256_KEY])
""")
sub(s, "searches(outerdict_stub, operation is Operation.COLLECT, log_path, context=context)",
    'searches(outerdict_stub, operation == "collect")')

# Report: the frozen set and the old set compare equal by membership.
d = named(new["report"], "donor_rows")
remove_kw(d)
sub(d, "context.expected_differing_resources", """{
    ox.openalex_author_search_log_path().name, ox.openalex_paper_title_log_path().name,
    OPENALEX_PAPER_TITLE_PARQUET_FILENAME}""")
sub(d, 'f"Source/donor resource differences: {sorted(registry ^ registered)}"',
    'f"Pinned source/donor resource differences: {sorted(registry ^ registered)}"')
r = named(new["report"], "report")
remove_kw(r)
splice(r.body, """
    with context.donor_db() as conn:
        data = donor_rows(conn, sample, registry, ids, approved, context=context)
""", """
    source = read_json(verify(MODE3, CONFIG_MODE3_HASH))
    if input(
        "Reading the all-mode3 donor database with DuckDB defaults may use substantial "
        "memory and CPU. Proceed? [y/N] "
    ).strip().lower() != "y":
        raise SystemExit("Cancelled before opening the all-mode3 donor database")
    with source_db(
        path=verify(Path(source["db_file"]), DONOR), duckdb_config=_DUCKDB_CONFIG
    ) as conn:
        data = donor_rows(conn, sample, registry, ids, approved)
""")

# Freeze: keep the extra predicate as an explicit proof obligation. Instead of
# deleting a guard from the candidate, insert precisely that guard into HEAD.
f = new["freeze"]
sub(named(f, "_work_titles"), 'f"{TITLE_LOG_KEY} SHA-256 for {path}: {file_sha256(path)}"',
    'f"{TITLE_LOG_KEY} SHA-256 for {REPL}: {file_sha256(path)}"')
ssn = named(f, "_ssn_innerdicts_by_author_id")
remove_kw(ssn, "config", "PipelineConfig")
splice(named(old["freeze"], ssn.name).body, "config = PipelineConfig.from_json(REPL)")
resolve = named(f, "_resolve")
remove_kw(resolve)
sub(resolve, "_ssn_innerdicts_by_author_id(list(dict.fromkeys(author_ids)), config=context.config)",
    "_ssn_innerdicts_by_author_id(list(dict.fromkeys(author_ids)))")
for prompt, cancel in [
    ("""f"Attempt resolution against {' and '.join(sources)}? [y/N] " """,
     "Cancelled before retrieval"),
    ('"Has the manual OuterDict mask been reviewed and finalized? [y/N] "',
     "Cancelled before opening the sample database")
]:
    body = resolve.body[3].body if "retrieval" in cancel else named(f, "freeze").body
    splice(body, f"if not context.confirm({prompt}): raise SystemExit({cancel!r})",
           f"answer = input({prompt})\n"
           f"if answer.strip().lower() != 'y': raise SystemExit({cancel!r})")
loop = named(old["freeze"], "_resolve").body[-2]
assert isinstance(loop, ast.For) and ast.unparse(loop.iter) == "keys.items()"
anchor = """require(list(map(source_key, card_rows(replacement))) == requested,
                   f"Cannot reproduce ordered SourceKeys: {k}")"""
guard = """require(replacement.draw_numbers == card.draw_numbers,
                  f"Draw mismatch for {k}: {card.draw_numbers} -> {replacement.draw_numbers}")"""
splice(loop.body, anchor, anchor + "\n" + guard)
print("OBLIGATION: HEAD +", guard)
fr = named(f, "freeze")
signature(fr, "context: MatchIneligibleContext")
splice(fr.body, "config = context.config\nentry = config.files_config[MASK_KEY]",
       "entry = read_json(REPL)['files_config'][MASK_KEY]")
splice(fr.body, """
    with context.sample_db() as conn:
        targets = sample_targets(conn, config)
        resolved = _resolve(targets, keys, context.sample_path, conn, context=context)
""", """
    config = read_json(BASE)
    path = sample_path(config)
    print(f"Verified sample database: {path}")
    with source_db(path) as conn:
        targets = sample_targets(conn, config)
        resolved = _resolve(targets, keys, path, conn)
""")
for k in tags:
    equal(old[k], new[k], k + (" (HEAD + draw obligation)" if k == "freeze" else ""))
    print("   ", ", ".join(functions(new[k])))

# Exhaust the dispatcher's closed sum of tags, not the operation arguments.
# For one explicit operation, index=0 and collected=None by construction.
entry = new["runner"]
equal(named(entry, "main").body, """
    args = _parse_args(argv)
    config = AiAugmentDetourConfig.from_json(args.config)
    context: IntendedContext = (RegressionContext(config=config, auto_confirm=args.yes)
        if args.regression else ReproducibleContext(
            config=config, donor_path=args.donor_db, auto_confirm=args.yes))
    monitor = ResourceMonitor()
    monitor.start()
    try:
        _run_operations(args, context)
    finally:
        print(peak_ram_message(monitor.stop()))
""", "runner maps --regression to RegressionContext")
run = named(entry, "_run_operations")
init, cache, each = run.body
equal([init, cache], """
    operations: tuple[Operation, ...] = (args.operation,) if args.operation else _OPERATIONS
    collected = None
""")
assert ast.unparse(each.iter) == "enumerate(operations)"
assert ast.unparse(each.target) == "(index, operation)"
assert not each.orelse and not each.body[0].orelse
equal(each.body[0].test, ast.parse("index and not context.auto_confirm", mode="eval").body)
dispatch = block(deepcopy(each.body[1:]))
splice(dispatch.body, "print(Locale.RUNNING_TEMPLATE.format(operation=operation))")
branches = {ast.unparse(s.test): s for s in ast.walk(dispatch) if isinstance(s, ast.If)}
splice(branches["operation is Operation.COLLECT"].body,
       "collected = collect(operation, context)", "collect(operation, context)")
splice(branches["operation is Operation.DRAFT"].body,
       "print(Locale.DRAFT_TEMPLATE.format(path=DRAFT))")
sub(dispatch, "collected or collect(operation, context)", "collect(operation, context)")
for call in ("precollect", "freeze"):
    sub(dispatch, call + "(context)", call + "()")
sub(dispatch, "collect(operation, context)", "collect(operation)", 2)
sub(dispatch, "report(targets, ids, original, sample, registry, context=context)",
    "report(targets, ids, original, sample, registry)")
Expand().visit(dispatch)
check, pre, col, monitor, start, protected = named(old["runner"], "main").body
assert ast.literal_eval(check.value.args[0].comparators[0]) == set(tags)
equal([monitor, start], "monitor = ResourceMonitor()\nmonitor.start()")
equal(protected.finalbody, "print(peak_ram_message(monitor.stop()))")
assert not protected.handlers and not protected.orelse


def dispatch_path(body, tag):
    out = []
    for s in body:
        if isinstance(s, ast.If):
            test = ast.unparse(s.test)
            options = {f"operation == {t!r}": t for t in tags}
            options.update({f"operation is Operation.{t.upper()}": t for t in tags})
            path = dispatch_path(s.body if options[test] == tag else s.orelse, tag)
            out.extend(path)
        else:
            out.append(s)
        if out and isinstance(out[-1], ast.Return):
            break
    return out


for tag in tags:
    path = dispatch_path([pre, col, *protected.body], tag)
    if isinstance(path[-1], ast.Return) and path[-1].value is None:
        path.pop()
    equal(path, dispatch_path(dispatch.body, tag), "single dispatch " + tag)
print("EXCLUDED: parser, new multi-operation cache/config lifecycle, "
      "standalone review-of-29, diagnostics/monitoring")

# Bridge the Git source versions associated with each historical operation.


def unchanged(rev, *paths):
    changes = git("diff", "--name-only", rev, BASE, "--", *paths)
    assert not changes, changes
    print("PASS", rev, "unchanged:", *paths)


unchanged("5b1b2a7", "src/*.py", "pyproject.toml", "pixi.lock", OLD_AI)
for rev in ("631d192", "f930a49"):
    changed = git("diff", "--name-only", rev, BASE, "--", "src/*.py", "pyproject.toml",
                  "pixi.lock", OLD_AI).decode().splitlines()
    assert set(changed) == {
        FILES["freeze"], M + "tests/test_freeze.py", "src/steps/step_07_match_xlsx.py"
    }
    print("PASS", rev, "precollect/draft: only Python changes were", *changed)
unchanged("1175c35", "src/helpers/openalex.py", "src/helpers/data_models",
          "src/helpers/vars.py", "src/helpers/schema.py", "src/helpers/name_matching.py",
          "src/helpers/duckdb_utils.py", "pixi.lock", OLD_AI, "config.repl.all_mode3.json",
          BACKEND + "helpers/vars.py", CARD_MODEL)
a, b = (tree(rev, AI_CONTEXT) for rev in ("1175c35", BASE))
for name, fn in functions(a).items():
    if name != "_load_ai_augment_singular_outerdict_blueprints":
        equal(fn, named(b, name))
print("PASS Dec 19 all AI context functions except unused Backend loader")
assert not git("diff", "--name-only", "1175c35", "1be59f5", "--", FILES["collect"])
early = tree("1175c35", FILES["collect"])
for name in ("top_id", "searches", "collect"):
    equal(no_doc(named(early, name)), no_doc(named(old["collect"], name)), "Dec 19 " + name)
initial = tree("1175c35", FILES["vars"])
for key, value in fields(initial).items():
    if key != "START":
        equal(value, fields(tree(BASE, FILES["vars"]))[key])
initial_helpers = tree("1175c35", FILES["helpers"])
for name in ("verify", "read_json", "require"):
    equal(named(initial_helpers, name), named(old["helpers"], name))
db = no_doc(named(initial_helpers, "source_db"))
equal(db.body, 'return duckdb.connect(str(path), read_only=True, '
               'config={"threads":1, "memory_limit":"128MB"})')
poor = ast.literal_eval(fields(old["vars"])["RESOURCE_POOR_DUCKDB_CONFIG"])
assert poor == {"threads": 1, "memory_limit": "128MB"}
t = named(early, "sample_inputs")
# Python dict overwrite keeps first insertion position and last matching value.
# Select the position i rather than b for each k, then look up base[i].
# Here base is a tuple, the predicates use the same enum, and this fold is pure.
equal(named(old["backend"], "staging_29_positions").body, """
    return {b.namekey.to_json_key(): i for i,b in enumerate(blueprints)
            if b.ai_augment_ineligibility_category in STAGING_29}
""")
equal(fields(old["backend"])["STAGING_29"], ast.parse("""{
    AiAugmentIneligibilityCategory.STAGING_PARTITION_2,
    AiAugmentIneligibilityCategory.STAGING_PARTITION_4_XLSX_NON_EXACT,
    AiAugmentIneligibilityCategory.STAGING_PARTITION_4_MULTIPLE_SSN}""", mode="eval").body)
lookup = named(old["helpers"], "sample_targets").body
equal(lookup[-1:], "return {key:base[i] for key,i in staging_29_positions(base).items()}")
splice(t.body, """
    categories = {
        Category.STAGING_PARTITION_2, Category.STAGING_PARTITION_4_XLSX_NON_EXACT,
        Category.STAGING_PARTITION_4_MULTIPLE_SSN,
    }
    targets = {b.namekey.to_json_key():b for b in base
               if b.ai_augment_ineligibility_category in categories}
""")
splice(t.body, lookup[:2])
db_block, = [s for s in t.body if isinstance(s, ast.With)]
splice(db_block.body, lookup[2:3], "targets = sample_targets(conn, config)")
sub(t, 'verify(HOST / config["db_file"], SOURCE)', "sample_path(config)")
equal(t, named(old["collect"], "sample_inputs"),
      "Dec 19 population and ordered target fold after helper extraction")

# 1be59f5 predates the new mask contract. Compare the evidence-producing functions
# only on the same original/approved ID maps. Do not claim identical file readers.
review = tree("1be59f5", M + "operations/review.py")
Expand().visit(review)
equal(named(review, "source_key"), named(old["helpers"], "source_key"))
donor = no_doc(deepcopy(named(old["report"], "donor_rows")))
draws, = [s for s in donor.body if isinstance(s, ast.For) and ast.unparse(s.iter) == "draws"]
test = draws.body[-1].body
splice(test, "approved_or_top_id = approved.get(key, ids[key])")
sub(draws, "approved_or_top_id", "approved.get(key, ids[key])")
splice(donor.body, """
    donor_ssns_for_target = {k:(d,ssn[d]) for k,d in best.items()}
    return aliases,origins,xlsx,donor_ssns_for_target
""", "return aliases,origins,xlsx,{k:(d,ssn[d]) for k,d in best.items()}")
equal(named(review, "donor_rows"), donor, "Dec 19 donor choice after inlining two locals")
for name in ("load_rows", "collate"):
    equal(named(review, name), named(old["report"], name), "Dec 19 " + name)
historical_report = deepcopy(named(review, "review"))
mode3_hash = ast.literal_eval(fields(old["vars"])["CONFIG_MODE3_HASH"])
sub(historical_report, repr(mode3_hash), "CONFIG_MODE3_HASH")
# Split explicitly at the old/new approved-ID decoders. They do *not* coincide.
now_report = named(old["report"], "report")
equal(historical_report.body[-13:-12],
      "approved = mask_ids(read_json(DRAFT), targets, filename=LOG.name)")
equal(now_report.body[-13:-12],
      "approved = mask_ids(read_json(DRAFT), targets, filename=ssn_filename(targets.values()))")
equal(historical_report.body[-12:-1], now_report.body[-12:-1],
      "Dec 19 from vetted-ID checks to TSV write")
assert not ast.compare(named(review, "proposed_mask"), named(old["draft"], "proposed_mask"))
print("NOT EQUIVALENT: Dec 19 review input and proposed_mask differ from Dec 27/HEAD draft")

# Projection of configurations used for the direct-ID query. Discover resource
# names from all files[...] in each reused main-pipeline function.


def config(rev, path=REPL):
    return json.loads(git("show", f"{rev}:{path}"))


ai, repl = config(BASE, OLD_AI), config(BASE)
ai_files, repl_files = ai["files_config"], repl["files_config"]
ssn_keys = set()
for path, name in (("src/helpers/resources.py", "register_ssn_parquets"),
                   ("src/steps/step_09_match_parquet.py", "materialize_ssn_papers"),
                   ("src/steps/step_09_match_parquet.py", "materialize_selected_ssn")):
    fn = named(tree(BASE, path), name)
    for x in ast.walk(fn):
        if isinstance(x, ast.Subscript) and isinstance(x.value, ast.Name) and x.value.id == "files":
            ssn_keys.add(ast.literal_eval(x.slice))
        if (isinstance(x, ast.Attribute) and isinstance(x.value, ast.Name)
                and x.value.id == "config"):
            assert x.attr in {"files_config", "match_rule_version"}
assert len(ssn_keys) == 9
for k in ssn_keys | {"openalex_paper_title_parquet"}:
    assert ai_files[k] == repl_files[k], k
assert ai["match_rule_version"]["ssn_hit"] == repl["match_rule_version"]["ssn_hit"] == 2
print("PASS same 9 SSN registrations, title Parquet and ssn_hit=2")
mask = "manual_outerdict_mask"
population = "openalex_author_search_log_population"
titles = "openalex_paper_title_log_29"
assert repl_files.keys() - ai_files.keys() == {mask, population, titles}
print("NOT DROP-IN:", OLD_AI, "lacks", *sorted(repl_files.keys() - ai_files.keys()))
pop_path = Path(ast.literal_eval(fields(old["vars"])["LOG"].args[0]))
assert Path(repl_files[population]["path"]) == pop_path
assert hashlib.sha256(git("show", f"{BASE}:config.repl.all_mode3.json")).hexdigest() == mode3_hash
for rev in ("1175c35", "1be59f5", "631d192", "f930a49", "5b1b2a7", "0a6110c", BASE):
    entries = config(rev)["files_config"]
    print(rev[:7], "COMMITTED pins (mask, population, titles), not necessarily run input:",
          *(entries.get(k, {}).get("sha256", "-") for k in (mask, population, titles)))
# Logical witness against the stronger claim that the *flag* pins the run.
# No choice of 29 NameKeys avoids this difference: the permutations disagree
# everywhere, the rank is copied into every replacement, and it is serialized.
constants = fields(tree(BASE, BACKEND + "helpers/vars.py"))
assert ast.literal_eval(constants["AI_AUGMENT_RND_START"]) == 1
equal(constants["EXPECTED_SOURCE_RESEARCHERS"], ast.parse(
    "EXPECTED_ELIGIBLE_RESEARCHERS + EXPECTED_INELIGIBLE_RESEARCHERS", mode="eval").body)
n = sum(ast.literal_eval(constants[key]) for key in
        ("EXPECTED_ELIGIBLE_RESEARCHERS", "EXPECTED_INELIGIBLE_RESEARCHERS"))
assert n == 307 and ai["sample_seed"] == 42
derive = named(tree(BASE, AI_CONTEXT), "_derive_ai_augment_singular_outerdicts")
splice(deepcopy(derive.body), """
    rnd_values = list(range(AI_AUGMENT_RND_START,
                            len(researchers_by_namekey) + AI_AUGMENT_RND_START))
    Random(sample_seed).shuffle(rnd_values)
    rnd_by_namekey = dict(zip(sorted(researchers_by_namekey), rnd_values, strict=True))
""")


def keywords(t, key):
    return [ast.unparse(x.value) for x in ast.walk(t)
            if isinstance(x, ast.keyword) and x.arg == key]


card_model = tree(BASE, CARD_MODEL)
assert keywords(derive, "ai_augment_rnd") == ["rnd_by_namekey[namekey]"]
assert keywords(resolve, "ai_augment_rnd") == ["card.ai_augment_rnd"]
serialized = named(card_model, "_AiAugmentSingularOuterDictJson")
assert keywords(serialized, "ai_augment_rnd") == ["value.ai_augment_rnd"]
left, right = list(range(1, n + 1)), list(range(1, n + 1))
Random(42).shuffle(left)
Random(48).shuffle(right)
assert all(x != y for x, y in zip(left, right, strict=True))
print("COUNTEREXAMPLE to mode alone: seeds 42 and 48 differ at all", n, "ranks; same DB hash.")

# The old Backend already required the draw invariant on every replacement.
check = named(old["backend"], "_apply_checked_replacements")
gate, = [s for s in ast.walk(check) if isinstance(s, ast.If) and isinstance(s.test, ast.BoolOp)]
equal(gate.test, ast.parse(
    "position is None or replacement.draw_numbers != blueprints[position].draw_numbers",
                          mode="eval").body)
assert len(gate.body) == 1 and isinstance(gate.body[0], ast.Raise)
print("GUARD: prior Backend acceptance against the same originals implies the new draw check,")
print("provided the frozen rows round-trip the draws. Old freeze alone did not imply it.")
print("CONDITIONAL: single operation, corresponding admitted config and operator answers,")
print("same ordered inputs, external results, runtime and file state; draws preserved.")
print("No assertion about uncommitted Mac files, new HTTP receipts, or a rebuilt database.")
assert snapshot() == blobs, "Candidate changed during verification"

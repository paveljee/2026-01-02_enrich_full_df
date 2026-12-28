"""Compare Step 7 in the worktree with 0df857d. Run at the repo root. No DB or config."""
import ast
import hashlib
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

BASE = "0df857d432d047dc2513874684afebb50cb718cd"
STEP = Path("src/steps/step_07_match_xlsx.py")
sys.path.insert(0, str(Path.cwd()))


class Inline(ast.NodeTransformer):
    """Substitute f-string arguments; rejoin adjacent literal parts without changing bytes."""

    def __init__(self, values):
        self.values = values

    def visit_Name(self, node):
        if isinstance(node.ctx, ast.Load) and node.id in self.values:
            return deepcopy(self.values[node.id])
        return node

    def visit_JoinedStr(self, node):
        parts = []
        for part in node.values:
            part = self.visit(part)
            if isinstance(part, ast.FormattedValue) and isinstance(part.value, ast.JoinedStr):
                assert part.conversion == -1 and part.format_spec is None
                parts.extend(part.value.values)
            else:
                parts.append(part)
        node.values = []
        for part in parts:
            if (isinstance(part, ast.Constant) and node.values
                    and isinstance(node.values[-1], ast.Constant)):
                node.values[-1].value += part.value
            else:
                node.values.append(part)
        return node


def expanded(module):
    tree = deepcopy(module)
    functions = {f.name: f for f in tree.body if isinstance(f, ast.FunctionDef)}
    run = functions.pop("run")
    assert set(functions) == {
        "xlsx_hcr_suffixes_sql", "xlsx_innerdict_fields_sql", "xlsx_population_sql",
    }
    statements, values = [], {}
    for stmt in run.body:
        stmt = Inline(values).visit(stmt)
        if isinstance(stmt, ast.Assign) and ast.unparse(stmt.targets[0]) == "match_payload_sql":
            values["match_payload_sql"] = stmt.value
        elif (isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Call)
              and ast.unparse(stmt.value.func) in functions):
            call = stmt.value
            helper = functions.pop(call.func.id)
            param, = helper.args.args
            arg, = call.args
            assert ast.unparse(arg) == param.arg
            kwargs = {kw.arg: kw.value for kw in call.keywords}
            assert kwargs.keys() == {p.arg for p in helper.args.kwonlyargs}
            *body, result = helper.body
            assert isinstance(result, ast.Return)
            if isinstance(result.value, ast.Tuple):
                assert not kwargs and ast.unparse(result.value) == ast.unparse(stmt.targets[0])
                statements.extend(body)
            else:
                assert not body
                values[stmt.targets[0].id] = Inline(kwargs).visit(result.value)
        else:
            statements.append(stmt)
    assert not functions
    run.body = statements
    tree.body = [s for s in tree.body if not isinstance(s, ast.FunctionDef) or s is run]
    return tree


def render(module, version, columns):
    # Evaluate original, unexpanded assignments and SQL strings only. No conn.execute calls.
    run = next(f for f in module.body if isinstance(f, ast.FunctionDef) and f.name == "run")
    statements = run.body
    start = next(i for i, s in enumerate(statements) if isinstance(s, ast.Assign)
                 and ast.unparse(s.targets[0]) == "hcr_payload_columns") + 1
    calls = [n for n in ast.walk(run)
             if isinstance(n, ast.Call) and ast.unparse(n.func) == "conn.execute"]
    calls.sort(key=lambda n: n.lineno)
    assert len(calls) == 4
    stop = next(i for i, s in enumerate(statements)
                if isinstance(s, ast.Expr) and s.value is calls[1])
    config = SimpleNamespace(match_rule_version=SimpleNamespace(xlsx_name=version))
    scope = dict(__package__="src.steps", __name__="check_step_07",
                 hcr_payload_columns=columns, context=SimpleNamespace(config=config))
    setup = ast.Module(body=module.body + statements[start:stop], type_ignores=[])
    exec(compile(setup, str(STEP), "exec"), scope)
    return tuple(eval(compile(ast.Expression(c.args[0]), str(STEP), "eval"), scope).encode()
                 for c in calls)


if not __debug__:
    raise SystemExit("Run with assertions enabled")
original = subprocess.check_output(["git", "show", f"{BASE}:{STEP}"])
current = STEP.read_bytes()
for label, source in (("base", original), ("worktree", current)):
    blob = subprocess.check_output(["git", "hash-object", "--stdin"], input=source)
    print(label, blob.decode().strip())
before, after = map(ast.parse, (original, current))
baseline, inlined = ast.dump(before), ast.dump(expanded(after))
assert baseline == inlined, "Different Python AST after inlining"
print("PASS expanded Python AST", hashlib.sha256(inlined.encode()).hexdigest())
for rule in (1, 2):
    for cols in ([], ["hcr.category"], ["hcr.category", "hcr.unnamed_6"], ['hcr.with"quote']):
        a, b = (render(m, rule, cols) for m in (before, after))
        assert a == b, f"SQL differs for v{rule}, {cols!r}"
        print(f"PASS v{rule} {cols!r} all four SQL strings byte-identical",
              hashlib.sha256(b"\0".join(b)).hexdigest())
assert current == STEP.read_bytes(), "Step 7 changed during comparison"

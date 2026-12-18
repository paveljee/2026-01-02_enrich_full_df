from __future__ import annotations

import json
import re
import subprocess
from itertools import product

import duckdb
import pytest

from src.helpers.outerdict_utils import (
    DRAW_COMPARATOR,
    draw_order_clause_sql,
    draw_order_key,
    draw_order_sql,
    draw_sort_ctes_sql,
    draw_sort_order_by_sql,
    split_draw_labels,
)
from src.helpers.vars import VALID_DRAW_NUMBER_PATTERN


def _bun_json(script: str) -> object:
    result = subprocess.run(
        ["bun", "-e", script],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return json.loads(result.stdout)


def test_draw_sort_ctes_use_complete_canonical_draw_keys() -> None:
    order = draw_sort_order_by_sql(
        source_key_col="namekey", filename_col="filename", fragment_col="fragment"
    )
    query = f"""
        WITH base(namekey, draw, filename, fragment) AS (
            VALUES ('A', 'pilot.10', 'a', 1), ('A', '1', 'a', 2),
                   ('B', 'pilot.2', 'b', 1), ('C', 'pilot.02', 'c', 1),
                   ('D', NULL, 'd', 1)
        ),
        {draw_sort_ctes_sql(draw_col='draw', source_key_col='namekey')}
        SELECT namekey, draw, source_draw_group, source_draw_num, source_draw_text
        FROM ranked ORDER BY {order}
    """
    with duckdb.connect(":memory:") as conn:
        assert conn.execute(query).fetchall() == [
            ("C", "pilot.02", 0, 2, "pilot.02"),
            ("B", "pilot.2", 0, 2, "pilot.2"),
            ("A", "pilot.10", 0, 10, "pilot.10"),
            ("A", "1", 0, 10, "pilot.10"),
            ("D", None, 3, None, None),
        ]
        invalid_query = f"""
            WITH base(namekey, draw, filename, fragment) AS (
                VALUES ('A', ' pilot.2', 'a', 1)
            ),
            {draw_sort_ctes_sql(draw_col='draw', source_key_col='namekey')}
            SELECT * FROM ranked ORDER BY {order}
        """
        with pytest.raises(duckdb.InvalidInputException, match="Invalid draw:"):
            conn.execute(invalid_query).fetchall()


def test_bun_comparator_matches_duckdb_draw_order_and_errors() -> None:
    cases = [
        ["10", "pilot.10", "2", "pilot.2"],
        ["2", "02", "pilot.2", "pilot.02"],
        [
            "pilot.9007199254740993",
            "pilot.9007199254740992",
            "9223372036854775807",
            "9007199254740993",
        ],
        ["1, pilot.2", "pilot.10", "2, pilot.1"],
        ["pilot.2, 1", "1, pilot.2", "pilot.10"],
    ]
    invalid = [
        "",
        "pilot.",
        "bad",
        " bad ",
        " pilot.2 ",
        "2 ",
        "0x10",
        "pilot.0b10",
        "-1",
        "pilot.-1",
        "1,pilot.2",
        "1,  pilot.2",
        "1, ",
        "9223372036854775808",
    ]
    script = (
        "const source = "
        + json.dumps(DRAW_COMPARATOR)
        + ";\n"
        + "const cases = "
        + json.dumps(cases)
        + ";\nconst invalid = "
        + json.dumps(invalid)
        + ";\n"
        + """
        new Bun.Transpiler({loader: "js", target: "browser"}).transformSync(source);
        const compare = (0, eval)("(" + source + ")");
        const ordered = cases.map(values => [...values].sort(compare));
        const errors = invalid.map(value => {
            try {
                compare(value, "1");
                return null;
            } catch (error) {
                return error.message;
            }
        });
        const nullOrdering = [compare(null, "1"), compare("1", null), compare(null, null)];
        console.log(JSON.stringify({ordered, errors, nullOrdering}));
        """
    )
    bun_result = _bun_json(script)
    assert isinstance(bun_result, dict)

    order = draw_order_clause_sql("draw")
    key_expressions = ", ".join(draw_order_sql("draw"))
    sql_ordered: list[list[str]] = []
    sql_errors: list[str] = []
    with duckdb.connect(":memory:") as conn:
        for values in cases:
            if all(", " not in value for value in values):
                placeholders = ", ".join("(?)" for _ in values)
                rows = conn.execute(
                    f"SELECT draw FROM (VALUES {placeholders}) AS draws(draw) ORDER BY {order}",
                    values,
                ).fetchall()
                sql_ordered.append([row[0] for row in rows])
                continue

            def sql_draw_keys(value: str) -> tuple[tuple[object, ...], ...]:
                draws = value.split(", ")
                placeholders = ", ".join("(?)" for _ in draws)
                rows = conn.execute(
                    f"SELECT {key_expressions} FROM (VALUES {placeholders}) AS draws(draw) "
                    f"ORDER BY {order}",
                    draws,
                ).fetchall()
                return tuple(rows)

            sql_ordered.append(sorted(values, key=sql_draw_keys))

        for value in invalid:
            with pytest.raises(duckdb.InvalidInputException) as exc_info:
                conn.execute(
                    f"SELECT draw FROM (SELECT ? AS draw) ORDER BY {order}",
                    [value],
                ).fetchall()
            sql_errors.append(
                str(exc_info.value).splitlines()[0].removeprefix("Invalid Input Error: ")
            )
            with pytest.raises(ValueError, match="^Invalid draw:"):
                draw_order_key(value)

    assert sql_ordered[0] == ["pilot.2", "pilot.10", "2", "10"]
    assert bun_result["ordered"] == sql_ordered
    assert bun_result["errors"] == sql_errors
    python_ordered = [
        sorted(values, key=lambda value: tuple(
            sorted(draw_order_key(draw) for draw in value.split(", "))
        ))
        for values in cases
    ]
    assert python_ordered == sql_ordered
    assert sorted([None, "2", "pilot.2"], key=draw_order_key) == [
        "pilot.2", "2", None
    ]
    assert bun_result["nullOrdering"] == [1, -1, 0]


def test_draw_order_clause_keeps_null_draws_last() -> None:
    order = draw_order_clause_sql("draw")
    with duckdb.connect(":memory:") as conn:
        rows = conn.execute(
            f"SELECT draw FROM (VALUES ('2'), (NULL), ('pilot.1')) AS draws(draw) "
            f"ORDER BY {order}"
        ).fetchall()
    assert rows == [("pilot.1",), ("2",), (None,)]


def test_split_draw_labels_validates_and_splits_combined_labels() -> None:
    assert split_draw_labels("1, pilot.2") == ("1", "pilot.2")
    with pytest.raises(ValueError, match="^Invalid draw:"):
        split_draw_labels("1, extra-2")


def test_regex_rejected_draws_raise_exact_duckdb_exception() -> None:
    # Exhaust short strings over representative character classes. For every
    # string outside the regex, draw_order_sql's CASE takes its error() branch;
    # the corpus checks DuckDB executes that branch, not just the SQL text.
    alphabet = ("0", "1", "p", ".", "x", " ", "'")
    regex_rejected = sorted(
        {
            candidate
            for length in range(4)
            for chars in product(alphabet, repeat=length)
            if re.fullmatch(VALID_DRAW_NUMBER_PATTERN, candidate := "".join(chars)) is None
        }
        | {
            "pilot.",
            "pilot.x",
            "pilot.1x",
            " pilot.1",
            "pilot.1 ",
            "pilot.1\n",
            "0x10",
            "-1",
            "1.0",
            "pilot.١",
            "١",
        },
        key=lambda value: (len(value), value),
    )
    assert all(re.fullmatch(VALID_DRAW_NUMBER_PATTERN, value) is None for value in regex_rejected)
    invalid = [*regex_rejected, "9223372036854775808"]
    script = (
        "const source = "
        + json.dumps(DRAW_COMPARATOR)
        + ";\nconst invalid = "
        + json.dumps(invalid)
        + ";\n"
        + """
        new Bun.Transpiler({loader: "js", target: "browser"}).transformSync(source);
        const compare = (0, eval)("(" + source + ")");
        console.log(JSON.stringify(invalid.map(value => {
            try {
                compare(value, "1");
                return null;
            } catch (error) {
                return error.message;
            }
        })));
        """
    )
    bun_errors = _bun_json(script)
    assert isinstance(bun_errors, list)
    order = draw_order_clause_sql("draw")
    with duckdb.connect(":memory:") as conn:
        for value, bun_error in zip(invalid, bun_errors, strict=True):
            with pytest.raises(duckdb.InvalidInputException) as exc_info:
                conn.execute(
                    f"SELECT draw FROM (SELECT ? AS draw) ORDER BY {order}",
                    [value],
                ).fetchall()
            assert type(exc_info.value) is duckdb.InvalidInputException
            assert bun_error is not None
            assert bun_error == f"Invalid draw: {value}"
            assert str(exc_info.value).endswith(bun_error)

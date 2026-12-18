"""Print the SQL comparisons in eval/queries.sql as markdown tables."""

import re
import sys

from eval.store import connect


def named_queries(path: str = "eval/queries.sql") -> dict[str, str]:
    parts = re.split(r"^-- name: (\w+)\n", open(path).read(), flags=re.M)
    return {parts[i]: parts[i + 1].strip().rstrip(";") for i in range(1, len(parts), 2)}


def markdown(cursor) -> str:
    cols = [d[0] for d in cursor.description]
    rows = cursor.fetchall()
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    lines += ["| " + " | ".join("" if v is None else str(v) for v in row) + " |" for row in rows]
    return "\n".join(lines)


def main() -> None:
    con = connect()
    wanted = sys.argv[1:] or ["config_comparison", "shown_vs_correct"]
    for name, sql in named_queries().items():
        if name in wanted:
            print(f"\n### {name}\n\n{markdown(con.execute(sql))}")


if __name__ == "__main__":
    main()

import re
from typing import Any

from django.db.backends.base.base import BaseDatabaseWrapper
from django.db.models import CharField, Lookup
from django.db.models.lookups import IRegex
from django.db.models.sql.compiler import SQLCompiler


@CharField.register_lookup
class NameContains(Lookup):
    """Search for text in a name with or without capital letters."""

    lookup_name = "name_contains"

    def as_sql(
        self, compiler: SQLCompiler, connection: BaseDatabaseWrapper
    ) -> tuple[str, list[Any]]:
        # SQLite and PostgreSQL with locale C can miss Cyrillic case pairs.
        pattern = []
        for char in self.rhs:
            lower, upper = char.lower(), char.upper()
            if not char.isascii() and len(lower) == len(upper) == 1 and lower != upper:
                pattern.append(f"[{re.escape(lower + upper + char)}]")
            else:
                pattern.append(re.escape(char))
        return IRegex(self.lhs, "".join(pattern)).as_sql(compiler, connection)

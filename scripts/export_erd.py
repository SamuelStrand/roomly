"""
Print the ER diagram of the ten Roomly models as DBML or Mermaid.

DBML (dbdiagram.io):
    python manage.py shell < scripts/export_erd.py > docs/ER_DIAGRAM.dbml
Mermaid (GitHub renders it in .md files):
    export ERD_FORMAT=mermaid
    python manage.py shell < scripts/export_erd.py > docs/ER_DIAGRAM.mmd
    unset ERD_FORMAT
PNG (needs Graphviz: brew install graphviz):
    export ERD_FORMAT=dot
    python manage.py shell < scripts/export_erd.py | dot -Tpng -o docs/roomly_erd.png
    unset ERD_FORMAT

The source is Django metadata after all migrations, so no column is missed.
"""

import os
import re

from django.apps import apps
from django.db.backends.postgresql.base import DatabaseWrapper
from django.db.models import Field, ForeignKey, Model, UniqueConstraint

MODELS = (
    "users.CustomUser",
    "spaces.Building",
    "spaces.SpaceType",
    "spaces.Equipment",
    "spaces.Space",
    "spaces.SpaceEquipment",
    "schedules.OpeningHours",
    "schedules.BlockedPeriod",
    "bookings.Booking",
    "notifications.Notification",
)
# PostgreSQL type names even when the local database is SQLite. Not connected.
POSTGRES = DatabaseWrapper({"NAME": "roomly", "OPTIONS": {}, "TIME_ZONE": None})


def column_type(field: Field) -> str:
    """Database type as PostgreSQL names it, e.g. varchar(255)."""
    db_type = field.db_type(POSTGRES) or "bigint"
    return db_type.replace("timestamp with time zone", "timestamptz").replace(" ", "_")


def unique_sets(model: type[Model]) -> list[tuple[str, ...]]:
    """Column groups of the model's UniqueConstraints."""
    return [
        tuple(model._meta.get_field(name).column for name in constraint.fields)
        for constraint in model._meta.constraints
        if isinstance(constraint, UniqueConstraint) and constraint.fields
    ]


def unique_expressions(model: type[Model]) -> list[str]:
    """
    Unique constraints on expressions, e.g. lower(trim(email)).

    Django shows them as Lower(Trim(F(email))); F(...) wraps a column name.
    """
    return [
        re.sub(r"F\((\w+)\)", r"\1", str(expression)).lower()
        for constraint in model._meta.constraints
        if isinstance(constraint, UniqueConstraint)
        for expression in constraint.expressions
    ]


def dbml_table(model: type[Model]) -> list[str]:
    """One DBML table with its columns, references and unique groups."""
    lines = [f"Table {model._meta.object_name} {{"]
    for field in model._meta.local_fields:
        settings = []
        if field.primary_key:
            settings.append("pk")
        if field.unique and not field.primary_key:
            settings.append("unique")
        settings.append("null" if field.null else "not null")
        if isinstance(field, ForeignKey):
            target = field.related_model._meta.object_name
            settings.append(f"ref: > {target}.id")
            on_delete = field.remote_field.on_delete.__name__
            settings.append(f"note: 'on_delete={on_delete}'")
        lines.append(f"  {field.column} {column_type(field)} [{', '.join(settings)}]")
    groups = unique_sets(model)
    expressions = unique_expressions(model)
    if groups or expressions:
        lines.append("  indexes {")
        lines.extend(f"    ({', '.join(columns)}) [unique]" for columns in groups)
        lines.extend(f"    (`{expression}`) [unique]" for expression in expressions)
        lines.append("  }")
    lines.append("}")
    return lines


def mermaid_lines(models: list[type[Model]]) -> list[str]:
    """One Mermaid erDiagram with all tables and relations."""
    lines = ["erDiagram"]
    relations = []
    for model in models:
        name = model._meta.object_name
        lines.append(f"    {name} {{")
        for field in model._meta.local_fields:
            keys = []
            if field.primary_key:
                keys.append("PK")
            if isinstance(field, ForeignKey):
                keys.append("FK")
                target = field.related_model._meta.object_name
                left = "|o" if field.null else "||"
                on_delete = field.remote_field.on_delete.__name__
                relations.append(
                    f'    {target} {left}--o{{ {name} : "{field.name} {on_delete}"'
                )
            if field.unique and not field.primary_key:
                keys.append("UK")
            kind = column_type(field).replace("(", "_").replace(")", "")
            optional = ' "null"' if field.null else ""
            line = f"        {kind} {field.column} {','.join(keys)}{optional}"
            lines.append(line.rstrip())
        for columns in unique_sets(model):
            lines.append(f'        unique_group {"_".join(columns)} "UNIQUE"')
        for expression in unique_expressions(model):
            name = re.sub(r"\W+", "_", expression).strip("_")
            lines.append(f'        unique_expr {name} "UNIQUE {expression}"')
        lines.append("    }")
    return lines + relations


def dot_lines(models: list[type[Model]]) -> list[str]:
    """Graphviz picture: one box per table, crow's foot on the "many" side."""
    lines = [
        "digraph roomly {",
        "    graph [rankdir=LR, splines=spline, nodesep=0.6, ranksep=1.4, dpi=150];",
        '    node [shape=plain, fontname="Helvetica", fontsize=11];',
        (
            '    edge [dir=both, arrowtail=crow, arrowhead=tee, fontname="Helvetica",'
            ' fontsize=9, color="#555555"];'
        ),
    ]
    edges = []
    for model in models:
        name = model._meta.object_name
        rows = [
            (
                '<tr><td bgcolor="#1f4e79" colspan="2"><font color="white">'
                f"<b>{name}</b></font></td></tr>"
            )
        ]
        for field in model._meta.local_fields:
            keys = []
            if field.primary_key:
                keys.append("PK")
            if isinstance(field, ForeignKey):
                keys.append("FK")
                target = field.related_model._meta.object_name
                on_delete = field.remote_field.on_delete.__name__
                edges.append(f'    {name} -> {target} [label="{on_delete}"];')
            if field.unique and not field.primary_key:
                keys.append("UK")
            column = f"<b>{field.column}</b>" if keys else field.column
            optional = "?" if field.null else ""
            kind = column_type(field) + optional
            rows.append(
                f'<tr><td align="left">{column} {" ".join(keys)}</td>'
                f'<td align="left"><font color="#666666">{kind}</font></td></tr>'
            )
        for columns in unique_sets(model):
            rows.append(
                f'<tr><td align="left" colspan="2"><i>unique ({", ".join(columns)})'
                "</i></td></tr>"
            )
        for expression in unique_expressions(model):
            rows.append(
                f'<tr><td align="left" colspan="2"><i>unique {expression}</i></td></tr>'
            )
        table = "".join(rows)
        lines.append(
            f'    {name} [label=<<table border="1" cellborder="0" cellspacing="0"'
            f' cellpadding="3">{table}</table>>];'
        )
    return lines + edges + ["}"]


all_models = [apps.get_model(label) for label in MODELS]
if os.environ.get("ERD_FORMAT") == "mermaid":
    print("\n".join(mermaid_lines(all_models)))
elif os.environ.get("ERD_FORMAT") == "dot":
    print("\n".join(dot_lines(all_models)))
else:
    for model in all_models:
        print("\n".join(dbml_table(model)))
        print()
total = sum(len(model._meta.local_fields) for model in all_models)
fk_count = sum(
    isinstance(field, ForeignKey)
    for model in all_models
    for field in model._meta.local_fields
)
comment = "%%" if os.environ.get("ERD_FORMAT") == "mermaid" else "//"
print(f"{comment} {len(MODELS)} models, {total} columns, {fk_count} foreign keys")

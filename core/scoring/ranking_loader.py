"""Load and validate complete swimmer-type rankings for the configured references."""

import csv
from collections.abc import Mapping, Sequence, Set
from pathlib import Path

from core.roster_scope import InputValidationError, validate_csv_shape


RankingTable = dict[tuple[str, str], int]


def _read_rows(path: Path, required_columns: set[str]) -> list[dict[str, str]]:
    try:
        with path.open(newline="", encoding="utf-8-sig") as source:
            validate_csv_shape(source, path.name)
            source.seek(0)
            reader = csv.DictReader(source)
            missing = required_columns - set(reader.fieldnames or [])
            if missing:
                raise InputValidationError(f"{path.name}: missing columns {', '.join(sorted(missing))}")
            return list(reader)
    except OSError as exc:
        raise InputValidationError(f"Could not read {path.name}. Check the selected reference file.") from exc
    except UnicodeError as exc:
        raise InputValidationError(f"Could not read {path.name}. Save the file as UTF-8.") from exc


def reference_ids(rows: Sequence[Mapping[str, str]], id_column: str) -> set[str]:
    """Read unique nonblank identifiers, preserving their spelling."""
    ids: set[str] = set()
    for row in rows:
        identifier = (row.get(id_column) or "").strip()
        if not identifier or identifier in ids:
            raise InputValidationError(f"Reference table must have a unique, nonblank {id_column} in every row")
        ids.add(identifier)
    if not ids:
        raise InputValidationError(f"Reference table must include at least one {id_column}")
    return ids


def validate_rankings(
    rows: Sequence[Mapping[str, str]],
    item_id_column: str,
    item_ids: Set[str],
    swimmer_type_ids: Set[str],
) -> RankingTable:
    """Require every configured type to rank every configured item exactly once."""
    label = f"{item_id_column.removesuffix('_id')} rankings".capitalize()
    ranks: RankingTable = {}
    by_type: dict[str, set[int]] = {type_id: set() for type_id in sorted(swimmer_type_ids)}
    for row in rows:
        type_id = row["swimmer_type_id"].strip()
        item_id = row[item_id_column].strip()
        if type_id not in swimmer_type_ids:
            raise InputValidationError(f"{label}: unknown swimmer type ID {type_id!r}")
        if item_id not in item_ids:
            raise InputValidationError(f"{label}: unknown lookup ID {item_id!r}")

        key = (type_id, item_id)
        if key in ranks:
            raise InputValidationError(f"{label}: duplicate ranking for swimmer type {type_id!r}, item {item_id!r}")

        try:
            rank = int(row["rank"])
        except ValueError as exc:
            raise InputValidationError(f"{label}: rank must be an integer for swimmer type {type_id!r}") from exc
        if not 1 <= rank <= len(item_ids):
            raise InputValidationError(f"{label}: ranks must be between 1 and {len(item_ids)} for swimmer type {type_id!r}")
        if rank in by_type[type_id]:
            raise InputValidationError(f"{label}: duplicate rank {rank} for swimmer type {type_id!r}")

        ranks[key] = rank
        by_type[type_id].add(rank)

    for type_id, type_ranks in by_type.items():
        if len(type_ranks) != len(item_ids):
            raise InputValidationError(
                f"{label}: incomplete rankings for swimmer type {type_id!r}. Rank every item exactly once."
            )
    return ranks


def load_rankings(source_dir: str | Path, kind: str, item_ids: Set[str], type_ids: Set[str]) -> RankingTable:
    path = Path(source_dir) / f"swimmer_type_{kind}_rankings.csv"
    item_id_column = f"{kind}_id"
    rows = _read_rows(path, {"swimmer_type_id", item_id_column, "rank"})
    return validate_rankings(rows, item_id_column, item_ids, type_ids)


class RankingLoader:
    """Load ranking tables against the lookups stored with them."""

    def __init__(self, source_dir: str | Path):
        self.source_dir = Path(source_dir)

    def load_all(self) -> tuple[RankingTable, RankingTable]:
        type_ids = self._reference_ids("swimmer_types", "swimmer_type_id")
        color_ids = self._reference_ids("personality_colors", "color_id")
        style_ids = self._reference_ids("instructor_styles", "style_id")
        return (
            load_rankings(self.source_dir, "color", color_ids, type_ids),
            load_rankings(self.source_dir, "style", style_ids, type_ids),
        )

    def _reference_ids(self, basename: str, id_column: str) -> set[str]:
        path = self.source_dir / f"{basename}.csv"
        return reference_ids(_read_rows(path, {id_column}), id_column)

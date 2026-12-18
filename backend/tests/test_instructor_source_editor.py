"""Blank profile values stay unknown until staff supply them."""

import csv
import io
from pathlib import Path
from zipfile import ZipFile

import pytest

from backend.instructor_source_editor import PROFILE_COLUMNS, load_profiles, save_profiles
from backend.spreadsheet_import import read_tabular_file_text
from solvers.python_cpsat.engine.partial_roster import missing_instructor_fields

TRAITS = {"color": {"1", "2", "3", "4"}, "style": {"1", "2", "3", "4", "5", "6"}}
QUALIFICATIONS = ["can_teach_babies", "can_teach_adults", "can_teach_adapted"]
COMPLETE = {
    "primary_color_id": "4", "secondary_color_id": "3", "primary_style_id": "2", "secondary_style_id": "1",
    "can_teach_babies": False, "can_teach_adults": True, "can_teach_adapted": False,
}
HEADER = "instructor_id,first_name,last_name," + ",".join(PROFILE_COLUMNS)


def _write_minimal_xlsx(path: Path, rows: list[list[str]]) -> None:
    def col_name(index: int) -> str:
        value = ""
        current = index + 1
        while current:
            current, rem = divmod(current - 1, 26)
            value = chr(ord("A") + rem) + value
        return value

    row_xml_parts = []
    for row_index, row in enumerate(rows, start=1):
        cell_parts = []
        for col_index, value in enumerate(row, start=1):
            escaped = (
                str(value)
                .replace("&", "&amp;")
                .replace("<", "&lt;")
                .replace(">", "&gt;")
            )
            cell_parts.append(
                f'<c r="{col_name(col_index - 1)}{row_index}" t="inlineStr"><is><t>{escaped}</t></is></c>'
            )
        row_xml_parts.append(f'<row r="{row_index}">{"".join(cell_parts)}</row>')

    worksheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(row_xml_parts)}</sheetData>'
        '</worksheet>'
    )

    with ZipFile(path, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '</Types>',
        )
        archive.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="xl/workbook.xml"/>'
            '</Relationships>',
        )
        archive.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets>'
            '</workbook>',
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            'Target="worksheets/sheet1.xml"/>'
            '</Relationships>',
        )
        archive.writestr("xl/worksheets/sheet1.xml", worksheet_xml)


def rows_of(path):
    return list(csv.DictReader(io.StringIO(read_tabular_file_text(path))))


def save(path, payload, name, **fields):
    row = next(row for row in payload["instructors"] if row["name"] == name)
    return save_profiles(path, TRAITS, payload["source_version"], [
        {"source_row_number": row["source_row_number"], **fields},
    ])


@pytest.fixture
def internal(tmp_path):
    path = tmp_path / "instructors.csv"
    # Keep a byte order mark, quoting and Windows line endings in the source.
    path.write_bytes((
        "\ufeff" + HEADER + ",notes\r\n"
        '007,Synthetic,One,1,2,3,4,,,,"a, b"\r\n'
        "008,Synthetic,Two,1,,3,4,yes,No,,\r\n"
        "009,Synthetic,Three,1,2,3,4,0,1,0,\r\n"
    ).encode("utf-8"))
    return path


def test_opening_shows_blanks_and_leaves_the_file_unchanged(internal):
    before = internal.read_bytes()
    payload = load_profiles(internal, TRAITS)
    assert internal.read_bytes() == before
    one, two, three = payload["instructors"]
    assert [row["instructor_id"] for row in payload["instructors"]] == ["007", "008", "009"]
    assert one["missing_fields"] == QUALIFICATIONS
    assert all(one[field] is None for field in QUALIFICATIONS)
    assert two["missing_fields"] == ["secondary_color_id", "can_teach_adapted"]
    assert (two["can_teach_babies"], two["can_teach_adults"]) == (True, False)
    assert three["missing_fields"] == []


def test_saving_one_field_changes_only_that_field(internal):
    before = rows_of(internal)
    saved = save(internal, load_profiles(internal, TRAITS), "Synthetic Two", secondary_color_id=4)
    after = rows_of(internal)
    assert after[1] == {**before[1], "secondary_color_id": "4"}
    assert [after[0], after[2]] == [before[0], before[2]]
    assert [row["missing_fields"] for row in saved["instructors"]] == [QUALIFICATIONS, ["can_teach_adapted"], []]
    # The worker reaches the same decision from the saved file.
    assert missing_instructor_fields(after[0], TRAITS) == QUALIFICATIONS
    assert missing_instructor_fields(after[1], TRAITS) == ["can_teach_adapted"]


def test_values_can_be_completed_and_cleared(internal):
    saved = save(internal, load_profiles(internal, TRAITS), "Synthetic One", **COMPLETE)
    assert saved["instructors"][0] | COMPLETE == saved["instructors"][0]
    assert missing_instructor_fields(rows_of(internal)[0], TRAITS) == []
    cleared = save(internal, saved, "Synthetic One", can_teach_adapted=None, primary_style_id=None)
    assert cleared["instructors"][0]["missing_fields"] == ["primary_style_id", "can_teach_adapted"]
    assert rows_of(internal)[0]["can_teach_adapted"] == ""


@pytest.mark.parametrize("marker", ["used_default_profile", "profile_source"])
def test_marked_defaults_are_not_confirmed_by_an_unrelated_edit(tmp_path, marker):
    path = tmp_path / "instructors.csv"
    path.write_text(
        f"{HEADER},{marker}\n007,Synthetic,One,1,2,6,5,1,1,1,1\n008,Synthetic,Two,1,2,6,5,1,1,1,1\n",
        encoding="utf-8",
    )
    payload = load_profiles(path, TRAITS)
    assert all(row["missing_fields"] == list(PROFILE_COLUMNS) for row in payload["instructors"])
    saved = save(path, payload, "Synthetic One", primary_color_id=3)
    one, two = rows_of(path)
    assert one["primary_color_id"] == "3" and one[marker] == "0"
    assert all(one[field] == "" for field in PROFILE_COLUMNS[1:])
    assert two[marker] == "1" and two["can_teach_adapted"] == "1"
    assert saved["instructors"][0]["missing_fields"] == list(PROFILE_COLUMNS[1:])


def test_file_without_profile_columns_gains_them_only_on_save(tmp_path):
    path = tmp_path / "instructors.csv"
    path.write_text("instructor_id,first_name,last_name\n007,Synthetic,One\n008,Synthetic,Two\n", encoding="utf-8")
    payload = load_profiles(path, TRAITS)
    assert "primary_color_id" not in path.read_text(encoding="utf-8")
    save(path, payload, "Synthetic One", **COMPLETE)
    one, two = rows_of(path)
    assert missing_instructor_fields(one, TRAITS) == []
    assert all(two[field] == "" for field in PROFILE_COLUMNS)


def test_rejected_saves_leave_the_file_unchanged(internal):
    payload = load_profiles(internal, TRAITS)
    before = internal.read_bytes()
    for number, fields in ((99, {"can_teach_babies": True}), (2, {"primary_color_id": 999})):
        with pytest.raises(ValueError):
            save_profiles(internal, TRAITS, payload["source_version"], [{"source_row_number": number, **fields}])
    assert internal.read_bytes() == before
    internal.write_bytes(before + b"010,Synthetic,Four,1,2,3,4,0,0,0,\r\n")
    with pytest.raises(ValueError, match="changed after it was opened"):
        save(internal, payload, "Synthetic One", can_teach_babies=True)
    assert len(rows_of(internal)) == 4


def test_unrecognized_values_are_reported_without_being_replaced(tmp_path):
    path = tmp_path / "instructors.csv"
    path.write_text(HEADER + "\n007,Synthetic,One,999,2,3,4,maybe,0,0\n", encoding="utf-8")
    row, = load_profiles(path, TRAITS)["instructors"]
    assert row["missing_fields"] == ["primary_color_id", "can_teach_babies"]
    assert row["primary_color_id"] == "999" and row["can_teach_babies"] is None
    assert rows_of(path)[0]["can_teach_babies"] == "maybe"


def test_unsupported_file_is_rejected(tmp_path):
    path = tmp_path / "instructors.csv"
    path.write_text("instructor_id\n007\n", encoding="utf-8")
    with pytest.raises(ValueError, match="supported"):
        load_profiles(path, TRAITS)


@pytest.mark.parametrize("suffix", [".csv", ".xlsx"])
def test_partner_staff_export(tmp_path, suffix):
    path = tmp_path / f"ActiveStaff{suffix}"
    source = [
        ["Staff ID", "Name", "Status", "Position"],
        ["00301", "Coach One", "Active", "Coach"],
        ["00302", "Customer Service Example", "Active", "Customer Service"],
        ["00303", "Leader, Youth", "Active", "Youth Leader"],
        ["00304", "Former Coach", "Inactive", "Coach"],
    ]
    if suffix == ".csv":
        with path.open("w", newline="", encoding="utf-8") as handle:
            csv.writer(handle).writerows(source)
    else:
        _write_minimal_xlsx(path, source)
    before = path.read_bytes()
    payload = load_profiles(path, TRAITS)
    assert path.read_bytes() == before
    assert [(row["instructor_id"], row["name"]) for row in payload["instructors"]] == [
        ("00301", "Coach One"), ("00303", "Youth Leader"),
    ]
    assert all(row["missing_fields"] == list(PROFILE_COLUMNS) for row in payload["instructors"])

    saved = save(path, payload, "Coach One", **COMPLETE)
    assert [row["missing_fields"] for row in saved["instructors"]] == [[], list(PROFILE_COLUMNS)]
    after = rows_of(path)
    assert [row["Staff ID"] for row in after] == ["00301", "00302", "00303", "00304"]
    assert after[0]["can_teach_babies"] == "0" and after[0]["can_teach_adults"] == "1"
    assert all(row[field] == "" for row in after[1:] for field in PROFILE_COLUMNS)
    with pytest.raises(ValueError, match="active instructor"):
        save_profiles(path, TRAITS, saved["source_version"], [{"source_row_number": 3, "can_teach_babies": True}])

"use strict";

const fs = require("node:fs/promises");
const path = require("node:path");

const csv = (...lines) => lines.join("\r\n") + "\r\n";
const history = (id) => csv("swimmer_id,instructor_id,session,num_sessions", `00106,${id},Spring,5`);
const pool = csv(
  "instructor_id,first_name,last_name,primary_color_id,secondary_color_id,primary_style_id,secondary_style_id,is_team_captain,can_teach_NL,can_teach_babies,can_teach_adults,can_teach_adapted",
  "00301,Synthetic,One,1,2,1,2,0,0,1,1,1", "00302,Synthetic,Two,2,1,2,1,0,0,1,1,1");
const marker = "PRIVATE-NOTE-MARKER";
const claim = ["00205", "Tue", "16:00", "16:30", "", ["00106"]];
const lessons = [
  // Two Keep requests compete. The quarter-hour slot overlaps, the recurring one just touches.
  ["00201", "Mon", "16:00", "16:30", "00301", ["00101", "00102"]],
  ["00202", "Mon", "16:00", "16:30", "00301", ["00103"]],
  ["00203", "Mon", "16:15", "16:45", "", ["00104"]],
  ["00204", '"Mon, Wed"', "16:30", "17:00", "", ["00105"]],
  claim,
  ["00206", "Thu", "16:00", "16:30", "", ["00107"]],
  ...Array.from({ length: 100 }, (_, i) => [`02${100 + i}`, "Fri", "16:00", "16:30", "", [`01${100 + i}`]]),
];

// Names are deliberately distinct from the IDs so leaks in an individual schedule are detectable.
const name = (id) => id === "00107" ? "Zoë 李" : "Student" + Number(id).toString(36);
function bundle(rows) {
  return JSON.stringify({
    format: "aqua-essence-jackrabbit-export", format_version: 2, exported_at: "2026-09-01T12:00:00Z",
    exporter: { name: "Jackrabbit Exporter", version: "1.1.0" },
    files: {
      "jackrabbit_students.csv": csv(
        "Student ID,Student First Name,Student Last Name,Family,Status,DOB,Age,Current Classes,Skill Level,Notes,Special Needs,Notes Capture Status,Special Needs Capture Status",
        ...rows.flatMap(([, , , , , ids]) => ids.map(id =>
          `${id},${name(id)},Example,Family,Active,1/1/2018,,Lesson,,${marker},,captured,blank`))),
      "jackrabbit_classes.csv": csv(
        "Class ID,Class,instructor_id,Instructors,Days,Start Time,End Time,Location,Status,Session,Start Date,End Date,Cat 1,Open,Size",
        ...rows.map(([id, days, start, end, staff, ids]) =>
          `${id},Lesson,${staff},,${days},${start},${end},Pool,Active,Fall 2026,8/31/2026,12/4/2026,RSS,1,${ids.length}`)),
      "jackrabbit_staff.csv": csv("Staff ID,Name,Status,Position,Instructor"),
      "jackrabbit_pairings.csv": csv("swimmer_id,class_id,instructor_id,class_name,session,status",
        ...rows.flatMap(([id, , , , , ids]) => ids.map(sid => `${sid},${id},,Lesson,,active`))),
    },
  });
}

async function fixtures(profile, mode) {
  const write = async (filename, value) => {
    const file = path.join(profile, filename);
    await fs.writeFile(file, value);
    return file;
  };
  // The exporter example has evidence but no active classes. Activate its enrolled class on a copy.
  const current = structuredClone(require("../../../backend/tests/fixtures/jackrabbit-v3.json"));
  const classes = current.files["jackrabbit_classes.csv"].split("\n");
  classes[1] = '000201,RSS 4 Synthetic,000301,Synthetic One,"Mon, Wed",4:00 PM,4:30 PM,Pool,Active,Term A,09/01/2026,12/18/2026,RSS,1,2';
  current.files["jackrabbit_classes.csv"] = csv(...classes);
  current.files["jackrabbit_staff.csv"] = current.files["jackrabbit_staff.csv"].replace("000301,,,", "000301,Synthetic One,Active,");
  return {
    bundle: await write("export.json", mode === "v3" ? JSON.stringify(current) : bundle(mode === "database" ? lessons : [claim])),
    profiles: await write("pool.csv", mode === "v3" ? pool.replace("00301", "000301") : pool),
    history: await write("one-run.csv", history("00302")),
    saved: history("00301") + (mode === "terms" ? csv("00106,00302,Winter,8") : ""),
  };
}

module.exports = { fixtures, lessons, marker, name };

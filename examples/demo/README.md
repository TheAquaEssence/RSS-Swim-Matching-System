# Synthetic demonstration data

Everything in this directory is synthetic and safe to use in tests, demos,
screenshots, and public distributions. It is separate from both the canonical
public ranking resources in `data/source/` and private runtime data under the
application-data directory.

## `matching/`

The four internal CSVs describe six synthetic swimmers booked into two
individual lessons and two fixed pairs on Wednesday from 18:30 to 19:00.
All instructor assignments start blank. Treat IDs as text to preserve leading
zeroes. The class rows define group membership, so `pair_id` stays blank in
the swimmer profiles.

### Run the demo

From the repository root with the development environment active, start the
source app on Windows with a fresh data directory in PowerShell.

```powershell
$scratch = Join-Path ([IO.Path]::GetTempPath()) ("aqua-demo-" + [guid]::NewGuid())
python start.py --data-dir $scratch
```

1. Under **Import from**, choose **Separate files for one slot** and select `classes.csv` first, then `swimmers.csv` and
   `instructors.csv` from `examples/demo/matching/`. Leave **Use saved
   instructor profiles** unchecked. The instructor file contains the complete
   available pool and teaching profiles for this slot.
2. For **Teaching history** on Import, select
   `historical_pairings.csv` from the same directory. Selecting a class file
   clears the previous history selection. The file applies to one successful
   run, so select it again before generating again.
3. Choose **Select slots**, confirm availability and choose **Match slot**. Open **Review results**. Check the four
   bookings in the results and the exported CSV.

| Class | Swimmers | Instructor | What to check |
| --- | --- | --- | --- |
| `00201` | `00101` | `1` | A two-year-old needs a baby-qualified instructor. |
| `00202` | `00102` | `2` | Adult qualification applies at age 18. |
| `00203` | `00103`, `00104` | `00303` | The second swimmer needs adapted teaching. |
| `00204` | `00105`, `00106` | `00304` | Both swimmers share this previous instructor. Unknown type for `00106` prompts review. |

To see a partial result, copy the entire `examples/demo/matching/` directory
to a temporary folder outside the repository, keeping the same
`examples/demo/matching/` subfolders. Remove only the row for `00303` from
the copied `instructors.csv`. Select all four copies in the order above so
the app recognizes the whole set as synthetic. Generate again, allowing at
least five seconds between run starts. The other three bookings still match.
The JSON response lists `00103` and `00104` separately under `unassigned`.
Check the exported CSV for their intact booking. Row `00203` keeps both
swimmer IDs and leaves the instructor blank.

### Run headless

Use this to verify a matching change without the desktop window. The app API
dispatches through `solver_wrapper.py`, as the desktop app does. From the
repository root with the development environment active, start the backend on
a fresh data directory. In PowerShell:

```powershell
$scratch = Join-Path ([IO.Path]::GetTempPath()) ("aqua-demo-" + [guid]::NewGuid())
python start.py --no-browser --port 8765 --data-dir $scratch
```

Then, in a second PowerShell window at the repository root:

```powershell
$api = "http://127.0.0.1:8765/api"
foreach ($p in "classes", "swimmers", "instructors", "historical_pairings") {
  $body = @{ purpose = $p; selected_path = "$PWD\examples\demo\matching\$p.csv" } | ConvertTo-Json
  Invoke-RestMethod "$api/pick_file" -Method Post -ContentType "application/json" -Body $body
}
Invoke-RestMethod "$api/generate" -Method Post -ContentType "application/json" -Body "{}" | ConvertTo-Json -Depth 6
```

On Linux, start the backend:

```sh
python start.py --no-browser --port 8765 --data-dir "$(mktemp -d)"
```

Then, in a second terminal at the repository root:

```sh
api=http://127.0.0.1:8765/api
for p in classes swimmers instructors historical_pairings; do
  curl -sf -H 'Content-Type: application/json' "$api/pick_file" \
    -d "{\"purpose\":\"$p\",\"selected_path\":\"$PWD/examples/demo/matching/$p.csv\"}"
done
curl -sf -X POST "$api/generate"
```

Keep `classes` first because selecting it clears the history selection. Expect
`ok` to be true, the four assignments in the table above and an empty
`unassigned` list. Stop the backend with Ctrl+C.

### Regenerate the fixtures

This maintainer command overwrites all four tracked matching files.

```powershell
python -m data_generation.generate_demo_matching --seed 42
```

Seed 42 selects instructor colors and styles. Seed 1042 (base seed + 1000)
selects the known swimmer types. The bookings, qualifications, Unknown type
and teaching history stay fixed across seeds.

## `database/`

Synthetic stand-ins for the private instructor and class-pairing imports used
by database tooling. Regenerate them deterministically with:

```powershell
python -m data_generation.generate_demo_source --seed 42
```

Neither generator writes into `data/source/`, application runtime storage, or
the retired and ignored `data/app_samples/` path.

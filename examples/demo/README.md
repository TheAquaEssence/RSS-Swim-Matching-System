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

1. In **Matching**, select `classes.csv` first, then `swimmers.csv` and
   `instructors.csv` from `examples/demo/matching/`. Leave **Use saved
   instructor profiles** unchecked. The instructor file contains the complete
   available pool and teaching profiles for this slot.
2. Under **Data & settings → History for this run**, select
   `historical_pairings.csv` from the same directory. Selecting a class file
   clears the previous history selection.
3. Return to **Matching** and click **Generate matching**. Check the four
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

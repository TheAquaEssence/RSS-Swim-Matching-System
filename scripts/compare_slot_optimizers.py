"""Compare minimum-cost flow with the CP-SAT baseline on synthetic fixed slots.

Each optimizer runs in its own process, one after the other, so times and peak
memory do not mix. Both receive identical seeded cases. The report counts
decision differences separately from tied alternatives, where every priority
has the same proven value and only the instructor choice differs.
"""

import argparse
import json
from collections import Counter
from importlib.metadata import version
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data_generation.slot_cases import KINDS, make_slot, solve  # noqa: E402
from solvers.python_cpsat.engine import flow_priorities, slot_quality  # noqa: E402

OPTIMIZERS = ("cp_sat", "flow")
# Everything the priority order determines. These must always agree.
DECISIONS = ("staffed", "claims", "backups_kept", "ranks", "backups", "measures", "incomparable", "shortage", "quality", "familiar")
# These follow from the chosen instructors, so ties may change them.
DETAILS = ("flags", "displaced", "original_minimum", "reasons")


def _peak_memory_mib():
    try:
        import resource
    except ImportError:  # Windows
        return None
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / (1024 * 1024 if sys.platform == "darwin" else 1024)


def _describe(matches, plan, familiar):
    quality = dict(plan.quality)
    original_minimum = quality.pop("original_minimum", None)
    edges = {(cid, m["instructor_id"]) for cid, m in matches.items()}
    return dict(
        assignment=sorted(edges),
        staffed=sorted(matches),
        claims=sorted((plan.ranks[e] for e in edges if e in plan.ranks), reverse=True),
        backups_kept=sorted((plan.backups[e] for e in edges if e in plan.backups), reverse=True),
        ranks=sorted(plan.ranks.items()),
        backups=sorted(plan.backups.items()),
        measures=sorted(plan.measures.items()),
        incomparable=sorted(s for s, codes in plan.flags.items() if "insufficient_teaching_history" in codes),
        shortage=plan.shortage,
        quality=quality,
        familiar=familiar,
        flags=sorted((sid, sorted(codes)) for sid, codes in plan.flags.items()),
        displaced=sorted(plan.displaced.items()),
        original_minimum=original_minimum,
        reasons=sorted(plan.reasons.items()),
    )


def run_child(optimizer, cases, repeats):
    familiar = {}
    record = slot_quality.record_quality

    def capture(plan, scores, kept, eligible, outcome):
        familiar.update(count=len(eligible.keys() & outcome.chosen.items()),
                        options=sorted((e, o["gap"]) for e, o in eligible.items()))
        record(plan, scores, kept, eligible, outcome)

    slot_quality.record_quality = flow_priorities.record_quality = capture
    solve(make_slot("ordinary", 3, 0), optimizer)  # Load native code outside the timings.
    loaded = _peak_memory_mib()
    for kind, size, seed in cases:
        times = []
        described = []
        for _ in range(repeats):
            case = make_slot(kind, size, seed)
            familiar.clear()
            started = perf_counter()
            try:
                result = solve(case, optimizer)
            except RuntimeError as exc:
                described.append(dict(error=str(exc)))
            else:
                described.append(_describe(*result, dict(familiar)))
            times.append((perf_counter() - started) * 1000)
        print(json.dumps(dict(times=times, result=described[0],
                              replayed=all(d == described[0] for d in described))), flush=True)
    print(json.dumps(dict(loaded=loaded, peak=_peak_memory_mib())))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", type=int, nargs="+", default=[4, 8, 12, 16])
    parser.add_argument("--seeds", type=int, default=3, help="cases per kind and size")
    parser.add_argument("--first-seed", type=int, default=0)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--kinds", nargs="+", choices=[*KINDS, "unlike_history"], default=list(KINDS))
    parser.add_argument("--child", choices=OPTIMIZERS, help=argparse.SUPPRESS)
    args = parser.parse_args()
    seeds = range(args.first_seed, args.first_seed + args.seeds)
    cases = [(k, n, s) for n in args.sizes for k in args.kinds for s in seeds]
    if args.child:
        run_child(args.child, cases, args.repeats)
        return 0

    outputs = {}
    for optimizer in OPTIMIZERS:
        completed = subprocess.run(
            [sys.executable, __file__, *sys.argv[1:], "--child", optimizer],
            cwd=ROOT, capture_output=True, text=True, check=False)
        if completed.returncode:
            print(completed.stderr, file=sys.stderr)
            return completed.returncode
        outputs[optimizer] = [json.loads(line) for line in completed.stdout.splitlines()]
    memory = {o: rows.pop() for o, rows in outputs.items()}

    totals = Counter()
    for (kind, size, seed), base, flow in zip(cases, outputs["cp_sat"], outputs["flow"], strict=True):
        totals["cases"] += 1
        totals["not reproduced on repeat"] += not (base["replayed"] and flow["replayed"])
        failed = [o for o, row in (("cp_sat", base), ("flow", flow)) if "error" in row["result"]]
        for optimizer in failed:
            totals[f"{optimizer} without a proven result"] += 1
            print(f"unproven {optimizer} {kind} size={size} seed={seed}")
        if failed:
            continue
        a, b = base["result"], flow["result"]
        different = [key for key in DECISIONS if a[key] != b[key]]
        if different:
            totals["decision differences"] += 1
            print(f"DIFFERENT {kind} size={size} seed={seed}: {', '.join(different)}")
        elif a["assignment"] != b["assignment"]:
            totals["tied alternatives"] += 1
        else:
            totals["identical assignments"] += 1
            for key in DETAILS:
                totals[f"identical assignment, different {key}"] += a[key] != b[key]

    print(f"Python {platform.python_version()}, ortools {version('ortools')}, {platform.system()}")
    for name, number in totals.items():
        print(f"{name}: {number}")
    print("size  optimizer  median ms  slowest ms")
    for size in args.sizes:
        for optimizer in OPTIMIZERS:
            times = [t for case, row in zip(cases, outputs[optimizer]) if case[1] == size for t in row["times"]]
            print(f"{size:4}  {optimizer:9}  {median(times):9.1f}  {max(times):10.1f}")
    for optimizer, usage in memory.items():
        if usage["peak"]:
            print(f"{optimizer} peak memory {usage['peak']:.0f} MiB, {usage['loaded']:.0f} MiB after loading")
    return 1 if totals["decision differences"] or totals["not reproduced on repeat"] else 0


if __name__ == "__main__":
    sys.exit(main())

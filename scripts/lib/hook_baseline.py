"""A check that counts a defect per hook against a baseline that may only fall."""
import argparse
import json


def run_baseline_check(argv, root, baseline, find, noun, advice):
    """Exit code: 0 when each hook's count of what FIND returns equals the BASELINE file, else 1.

    FIND maps a hook's source to the lines at fault, NOUN names one of them,
    and ADVICE says what to do instead. `--update-baseline` in ARGV writes the
    counts of the tree at ROOT instead.
    """
    parser = argparse.ArgumentParser(description=f"Count each {noun} in the hooks against {baseline}.")
    parser.add_argument("--update-baseline", action="store_true", help="rewrite the baseline from the current tree")
    args = parser.parse_args(argv)
    hooks = [path for path in sorted((root / "hooks").glob("*.py")) if not path.name.startswith("test-")]
    lines = {path.name: find(path.read_text(encoding="utf-8")) for path in hooks}
    counts = {name: len(found) for name, found in lines.items() if found}
    if args.update_baseline:
        (root / baseline).write_text(json.dumps(counts, indent=2) + "\n", encoding="utf-8")
        print(f"baseline written: {sum(counts.values())} {noun}(s) in {len(counts)} hook(s)")
        return 0
    expected = json.loads((root / baseline).read_text(encoding="utf-8"))
    wrong = [name for name in sorted({*counts, *expected}) if counts.get(name, 0) != expected.get(name, 0)]
    for name in wrong:
        now, before = counts.get(name, 0), expected.get(name, 0)
        fix = (f"{advice} (lines {lines[name]})" if now > before
               else "run this check with --update-baseline and commit the result")
        print(f"::error file=hooks/{name}::{now} {noun}(s), baseline {before}: {fix}")
    print(f"examined {len(hooks)} hook(s): {sum(counts.values())} {noun}(s) in {len(counts)} hook(s)")
    return 1 if wrong else 0

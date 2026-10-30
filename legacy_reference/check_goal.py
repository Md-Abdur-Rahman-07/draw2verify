"""Compare a checked simulation result with the user's voltage goal."""

import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path

from read_circuit import reject_nonfinite, save_json


def check_goal(result, target, tolerance):
    if not isinstance(result, dict):
        raise ValueError("Simulation result must be a JSON object.")

    if result.get("status") != "PASS":
        raise ValueError(
            "The numerical verification did not pass. "
            "Resolve that before checking the design goal."
        )

    actual = result.get("simulated_out_v")
    if type(actual) not in (int, float) or not math.isfinite(actual):
        raise ValueError("Missing or invalid simulated output voltage.")

    if not math.isfinite(target):
        raise ValueError("Target voltage must be finite.")

    if not math.isfinite(tolerance) or tolerance < 0:
        raise ValueError("Tolerance must be finite and non-negative.")

    difference = abs(actual - target)
    meets_goal = difference <= tolerance

    return {
        "status": "GOAL_MET" if meets_goal else "GOAL_NOT_MET",
        "actual_out_v": actual,
        "target_out_v": target,
        "allowed_difference_v": tolerance,
        "absolute_difference_v": difference,
        "note": (
            "Applies to the interpreted circuit under the simulation's "
            "recorded assumptions. This does not verify image accuracy."
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("simulation_result", type=Path)
    parser.add_argument("--target", type=float, required=True)
    parser.add_argument("--tolerance", type=float, required=True)
    args = parser.parse_args()

    try:
        result = json.loads(
            args.simulation_result.read_text(encoding="utf-8"),
            parse_constant=reject_nonfinite,
        )

        report = check_goal(result, args.target, args.tolerance)
        report["source_simulation"] = str(
            args.simulation_result.resolve()
        )

        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        output = (
            args.simulation_result.parent / f"goal_check_{stamp}.json"
        )
        save_json(output, report)

        print(f"Actual output: {report['actual_out_v']:.6f} V")
        print(f"Target output: {args.target:.6f} V")
        print(f"Allowed difference: +/- {args.tolerance:.6f} V")
        print(f"Goal check: {report['status']}")
        print(f"Saved to: {output}")

        return 0 if report["status"] == "GOAL_MET" else 1

    except (ValueError, OSError) as exc:
        print(f"Goal check could not run: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
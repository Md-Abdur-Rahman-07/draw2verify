"""Propose and test an R1 change for an unloaded resistor divider."""

import argparse
import copy
import json
import math
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from read_circuit import ROOT, reject_nonfinite, save_json
from simulate_circuit import read_divider, resistance_ohms
from check_goal import check_goal


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("circuit", type=Path)
    parser.add_argument("--vin", type=float, required=True)
    parser.add_argument("--target", type=float, required=True)
    parser.add_argument("--tolerance", type=float, required=True)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()

    try:
        if not all(
            math.isfinite(value)
            for value in (args.vin, args.target, args.tolerance)
        ):
            raise ValueError("Supply, target, and tolerance must be finite.")

        if not 0 < args.target < args.vin:
            raise ValueError(
                "This tool requires a positive target below the supply voltage."
            )

        if args.tolerance < 0:
            raise ValueError("Tolerance cannot be negative.")

        original = json.loads(
            args.circuit.read_text(encoding="utf-8"),
            parse_constant=reject_nonfinite,
        )

        upper, lower = read_divider(original)
        old_upper_ohms = resistance_ohms(upper)
        lower_ohms = resistance_ohms(lower)

        # Vout = Vin * Rlower / (Rupper + Rlower)
        # Solve for Rupper while keeping Rlower unchanged.
        new_upper_ohms = lower_ohms * (
            (args.vin - args.target) / args.target
        )

        if not math.isfinite(new_upper_ohms) or new_upper_ohms <= 0:
            raise ValueError("Calculated resistance is invalid.")

        proposed = copy.deepcopy(original)

        for component in proposed["components"]:
            if component["id"] == upper["id"]:
                component["value"] = new_upper_ohms
                component["unit"] = "Ω"

        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        folder = args.output_dir.resolve() if args.output_dir else ROOT / "outputs" / f"proposal_{stamp}"
        folder.mkdir(parents=True)

        proposed_path = folder / "proposed_circuit.json"
        save_json(folder / "original_circuit.json", original)
        save_json(proposed_path, proposed)

        proposal = {
            "status": "PROPOSED_NOT_YET_TESTED",
            "source_circuit": str(args.circuit.resolve()),
            "changed_component": upper["id"],
            "old_resistance_ohms": old_upper_ohms,
            "new_resistance_ohms": new_upper_ohms,
            "unchanged_lower_resistor": lower["id"],
            "target_v": args.target,
            "tolerance_v": args.tolerance,
            "assumptions": {
                "ideal_external_supply_v": args.vin,
                "output_load": "none",
                "resistors": "ideal",
            },
            "limitations": (
                "Calculated ideal resistance. Standard part availability, "
                "component tolerances, and power ratings are not checked."
            ),
        }
        save_json(folder / "proposal.json", proposal)

        print(
            f"Proposed change: {upper['id']} "
            f"{old_upper_ohms:g} ohms -> {new_upper_ohms:g} ohms",
            flush=True,
        )
        print("Original circuit preserved.", flush=True)
        print("Testing the proposed circuit...", flush=True)

        result = subprocess.run(
            [
                sys.executable,
                str(ROOT / "simulate_circuit.py"),
                str(proposed_path),
                "--vin",
                str(args.vin),
            ],
            cwd=ROOT,
            timeout=60,
        )

        if result.returncode != 0:
            proposal["status"] = "SIMULATION_STEP_FAILED"
            save_json(folder / "proposal.json", proposal)
            print(f"Proposal did not pass simulation checks. See: {folder}")
            return 1

        # This new proposal folder should contain exactly one simulation.
        result_files = list(folder.glob("simulation_*/result.json"))
        if len(result_files) != 1:
            raise ValueError("Could not identify a unique simulation result.")

        simulation = json.loads(
            result_files[0].read_text(encoding="utf-8"),
            parse_constant=reject_nonfinite,
        )
        goal = check_goal(simulation, args.target, args.tolerance)
        goal["source_simulation"] = str(result_files[0].resolve())
        save_json(folder / "goal_check.json", goal)

        passed = goal["status"] == "GOAL_MET"
        proposal["status"] = (
            "TESTED_GOAL_MET" if passed else "TESTED_GOAL_NOT_MET"
        )
        proposal["simulated_out_v"] = goal["actual_out_v"]
        save_json(folder / "proposal.json", proposal)

        print(f"\nProposed output: {goal['actual_out_v']:.6f} V")
        print(f"Goal check: {goal['status']}")
        print(f"Saved to: {folder}")
        print("Result applies to the recorded ideal simulation assumptions.")

        return 0 if passed else 1

    except subprocess.TimeoutExpired:
        print("Simulation timed out. Proposal is not verified.")
        return 1
    except (ValueError, OSError) as exc:
        print(f"Proposal could not complete: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
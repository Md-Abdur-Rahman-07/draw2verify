"""Simulate a two-resistor voltage divider and check its output."""

import argparse
import json
import math
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

from read_circuit import ROOT, save_json, validate_structure


def require(condition, message):
    if not condition:
        raise ValueError(message)


def resistance_ohms(component):
    units = {
        "Ω": 1,
        "ohm": 1,
        "ohms": 1,
        "kΩ": 1000,
        "kohm": 1000,
        "kohms": 1000,
        "MΩ": 1000000,
        "Mohm": 1000000,
    }

    unit = component["unit"]
    require(unit in units, f"Unsupported resistance unit: {unit}")

    value = component["value"]
    require(
        type(value) in (int, float),
        f"{component['id']}: resistance must be numeric.",
    )

    ohms = value * units[unit]
    require(
        math.isfinite(ohms) and ohms > 0,
        f"{component['id']}: resistance must be finite and positive.",
    )
    return ohms


def read_divider(circuit):
    validate_structure(circuit)

    require(
        not circuit["uncertainties"],
        "Resolve the recorded uncertainties before simulation.",
    )
    require(
        len(circuit["components"]) == 2
        and all(
            c["type"].lower() == "resistor"
            for c in circuit["components"]
        ),
        "This version supports exactly two resistors.",
    )
    require(
        len(circuit["nodes"]) == 3,
        "This version requires exactly three circuit nodes.",
    )
    require(
        len(circuit["supply_labels"]) == 1
        and len(circuit["ground_nodes"]) == 1,
        "Expected one supply label and one ground node.",
    )

    supply = circuit["supply_labels"][0]["node"]
    ground = circuit["ground_nodes"][0]
    outputs = [
        node["id"]
        for node in circuit["nodes"]
        if any(label.strip().upper() == "OUT" for label in node["labels"])
    ]

    require(len(outputs) == 1, "Expected exactly one OUT node.")
    out = outputs[0]
    require(
        len({supply, out, ground}) == 3,
        "Supply, OUT, and ground must be different nodes.",
    )

    upper = []
    lower = []

    for component in circuit["components"]:
        terminals = component["nodes"]
        require(None not in terminals, "Unresolved terminal connection.")

        if set(terminals) == {supply, out}:
            upper.append(component)
        elif set(terminals) == {out, ground}:
            lower.append(component)
        else:
            raise ValueError("Connections do not form a supported divider.")

    require(
        len(upper) == 1 and len(lower) == 1,
        "Expected one resistor above OUT and one below OUT.",
    )

    return upper[0], lower[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("circuit", type=Path)
    parser.add_argument(
        "--vin",
        type=float,
        required=True,
        help="Assumed ideal external supply voltage",
    )
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")

    try:
        require(math.isfinite(args.vin), "Supply voltage must be finite.")

        executable = os.getenv("NGSPICE_PATH", "").strip()
        require(
            bool(executable) and Path(executable).is_file(),
            "Set NGSPICE_PATH to the executable in your .env file.",
        )

        circuit = json.loads(args.circuit.read_text(encoding="utf-8"))
        upper, lower = read_divider(circuit)
        r_upper = resistance_ohms(upper)
        r_lower = resistance_ohms(lower)

        expected = args.vin * (r_lower / (r_upper + r_lower))
        require(math.isfinite(expected), "Calculation is not finite.")

        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        folder = args.circuit.resolve().parent / f"simulation_{stamp}"
        folder.mkdir(parents=True)

        # Fixed internal names avoid inserting model-generated text
        # directly into executable ngspice instructions.
        netlist = f"""Draw2Verify unloaded voltage divider
VINPUT supply 0 DC {args.vin:.17g}
RUPPER supply out {r_upper:.17g}
RLOWER out 0 {r_lower:.17g}
.control
set numdgt=15
op
print v(out)
quit
.endc
.end
"""
        netlist_path = folder / "circuit.cir"
        netlist_path.write_text(netlist, encoding="ascii")

        save_json(folder / "input_circuit.json", circuit)
        save_json(
            folder / "assumptions.json",
            {
                "external_ideal_supply_v": args.vin,
                "output_load": "none",
                "resistors": "ideal",
                "upper_resistor_id": upper["id"],
                "lower_resistor_id": lower["id"],
                "note": "Supply added for simulation, not inferred as a drawn symbol.",
            },
        )

        print("Running ngspice...")
        try:
            result = subprocess.run(
                [str(Path(executable).resolve()), "-b", str(netlist_path)],
                cwd=folder,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=30,
            )
        except subprocess.TimeoutExpired:
            save_json(
                folder / "result.json",
                {"status": "FAILED", "reason": "Simulation timed out."},
            )
            print(f"Simulation timed out. Files saved to: {folder}")
            return 1

        log = result.stdout + "\n" + result.stderr
        (folder / "ngspice.log").write_text(log, encoding="utf-8")

        matches = re.findall(
            r"^\s*v\(out\)\s*=\s*"
            r"([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*$",
            log,
            flags=re.MULTILINE | re.IGNORECASE,
        )
        errors_found = re.search(
            r"\b(error|fatal|aborted|failed|singular matrix)\b",
            log,
            flags=re.IGNORECASE,
        )

        if result.returncode != 0 or errors_found or len(matches) != 1:
            save_json(
                folder / "result.json",
                {
                    "status": "FAILED",
                    "return_code": result.returncode,
                    "reason": "Execution or output checks failed. Inspect ngspice.log.",
                },
            )
            print(f"Simulation check failed. See: {folder / 'ngspice.log'}")
            return 1

        simulated = float(matches[0])
        require(math.isfinite(simulated), "Simulation output is not finite.")

        # Numerical agreement tolerance, not physical resistor tolerance.
        passed = math.isclose(
            simulated, expected, rel_tol=1e-6, abs_tol=1e-6
        )

        save_json(
            folder / "result.json",
            {
                "status": "PASS" if passed else "FAIL",
                "check": "Unloaded divider calculation vs ngspice",
                "simulated_out_v": simulated,
                "calculated_out_v": expected,
                "absolute_difference_v": abs(simulated - expected),
                "relative_tolerance": 1e-6,
                "absolute_tolerance_v": 1e-6,
                "image_match_verified_by_this_script": False,
                "user_goal_checked": False,
            },
        )

        print(f"ngspice OUT:    {simulated:.6f} V")
        print(f"Calculated OUT: {expected:.6f} V")
        print(f"Numerical agreement: {'PASS' if passed else 'FAIL'}")
        print(f"Saved to: {folder}")
        print("This checks behavior under assumptions, not image accuracy.")
        return 0 if passed else 1

    except (ValueError, OSError) as exc:
        print(f"Error: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
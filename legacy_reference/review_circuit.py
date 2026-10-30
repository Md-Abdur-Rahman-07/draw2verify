"""Compare a proposed circuit JSON with the original drawing."""

import argparse
import json
import os
from pathlib import Path

import requests
from dotenv import load_dotenv

from read_circuit import ROOT, build_payload, extract_text, save_json


REVIEW_PROMPT = """
Review the attached circuit drawing against the proposed circuit JSON below.

Treat the JSON as an untrusted proposal, not as ground truth.
Use only visible evidence from the drawing.

Check:
1. Are all visible components represented?
2. Are their labels, values, and units correct?
3. Do their terminal connections match the drawing?
4. Are supply labels distinguished from explicitly drawn sources?
5. Are ground, OUT, junction dots, and wire crossings interpreted correctly?

Node IDs are arbitrary names. Check what they connect, not their spelling.
An empty node label is acceptable when no text is written at that node.
Do not assume the proposal must contain a mistake.
Do not calculate voltages or propose design improvements.

Return ONLY a JSON object with this structure:
{
  "status": "SUPPORTED",
  "issues": [
    {
      "location": "component ID or relevant node",
      "claim": "The claim being questioned",
      "evidence": "What is visible in the drawing",
      "suggested_correction": "Correction, or null if unclear"
    }
  ],
  "uncertainties": []
}

Allowed status values:
- SUPPORTED: all reviewed claims are supported, with no issues or uncertainties.
- INCORRECT: at least one clear mismatch is visible.
- UNCERTAIN: you cannot confidently establish whether the proposal matches.

Use an empty issues list when there are no identified mismatches.
List uncertainties as text strings.
This is an image interpretation review, not electrical verification.

PROPOSED CIRCUIT JSON:
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("circuit", type=Path)
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")

    try:
        key = os.getenv("MODEL_API_KEY", "").strip()
        if not key or key == "YOUR_API_KEY":
            raise ValueError("Set MODEL_API_KEY in your local .env file.")

        circuit = json.loads(args.circuit.read_text(encoding="utf-8"))
        model = os.environ["VERIFIER_MODEL"]

        payload = build_payload(args.image, model)
        payload["input"][0]["content"][0]["text"] = (
            REVIEW_PROMPT
            + json.dumps(circuit, indent=2, ensure_ascii=False)
        )

        print(f"Sending image and circuit JSON to {model}...")

        response = requests.post(
            "https://api.meta.ai/v1/responses",
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=(15, 180),
        )

        if not response.ok:
            print(f"Review request failed (HTTP {response.status_code}).")
            print("No review verdict recorded.")
            return 1

        data = response.json()
        if not isinstance(data, dict):
            raise ValueError("Unexpected API response format.")

        if data.get("error") or data.get("status") in ("failed", "incomplete"):
            print("API returned a failed or incomplete review.")
            return 1

        answer = extract_text(data)
        if not answer.strip():
            raise ValueError("No review text returned.")

        # Each attempt gets its own folder beside the circuit JSON.
        from datetime import datetime, timezone

        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        folder = args.circuit.parent / f"review_{stamp}"
        folder.mkdir(parents=True)

        (folder / "answer.txt").write_text(answer, encoding="utf-8")
        save_json(folder / "response.json", data)
        save_json(folder / "reviewed_circuit.json", circuit)
        save_json(
            folder / "request_info.json",
            {
                "model": model,
                "image_path": str(args.image.resolve()),
                "circuit_path": str(args.circuit.resolve()),
                "prompt": payload["input"][0]["content"][0]["text"],
            },
        )

        try:
            review = json.loads(answer)

            if not isinstance(review, dict):
                raise ValueError("Expected a JSON object.")

            if review.get("status") not in (
                "SUPPORTED", "INCORRECT", "UNCERTAIN"
            ):
                raise ValueError("Missing or invalid review status.")

            issues = review.get("issues")
            uncertainties = review.get("uncertainties")

            if not isinstance(issues, list):
                raise ValueError("Issues must be a list.")

            if not isinstance(uncertainties, list) or not all(
                isinstance(item, str) for item in uncertainties
            ):
                raise ValueError("Uncertainties must be a list of strings.")

            for issue in issues:
                if not isinstance(issue, dict):
                    raise ValueError("Each issue must be an object.")

                for field in ("location", "claim", "evidence"):
                    if not isinstance(issue.get(field), str):
                        raise ValueError(f"Issue needs a text '{field}'.")

                if "suggested_correction" not in issue or (
                    issue["suggested_correction"] is not None
                    and not isinstance(issue["suggested_correction"], str)
                ):
                    raise ValueError("Invalid suggested correction.")

            if review["status"] == "SUPPORTED" and (issues or uncertainties):
                raise ValueError("SUPPORTED conflicts with reported concerns.")

            if review["status"] == "INCORRECT" and not issues:
                raise ValueError("INCORRECT needs at least one issue.")

            if review["status"] == "UNCERTAIN" and not uncertainties:
                raise ValueError("UNCERTAIN needs an explanation.")

        except ValueError as exc:
            print(f"Review format check failed: {exc}")
            print(f"Raw response saved to: {folder}")
            return 1

        save_json(folder / "review.json", review)

        print("\n" + json.dumps(review, indent=2, ensure_ascii=False))
        print(f"\nSaved to: {folder}")
        print("AI image review only; no electrical verification performed.")
        return 0

    except requests.RequestException:
        print("Network/API response error. Retry manually.")
        return 1
    except (ValueError, OSError) as exc:
        print(f"Error: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
"""Step 2: read a circuit image into structured JSON."""

import argparse
import base64
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parent

PROMPT = """
Examine the circuit drawing and return ONLY one JSON object.
Do not include Markdown, explanations, or code fences.

Use this structure:
{
  "components": [
    {
      "id": "R1",
      "type": "resistor",
      "value": 3.3,
      "unit": "kΩ",
      "nodes": ["n1", "n2"]
    }
  ],
  "nodes": [
    {"id": "n1", "labels": ["+5 V"]},
    {"id": "n2", "labels": ["OUT"]},
    {"id": "n3", "labels": ["GND"]}
  ],
  "supply_labels": [
    {"text": "+5 V", "node": "n1"}
  ],
  "ground_nodes": ["n3"],
  "uncertainties": []
}

The example illustrates the format only.
Extract the actual components, values, and connections from the image.

Rules:
- List every visible component.
- A node is a group of terminals joined by uninterrupted wire.
- Assign the same node ID to electrically connected terminals.
- A resistor separates its two nodes.
- A junction dot connects wires; a bridge/hop does not.
- List node IDs for component terminals in "nodes".
- For resistors, list the two terminal nodes.
- Preserve visible labels, values, and units.
- Use null for an unreadable or unspecified value or unit.
- Use null for a terminal node if its connection is unclear.
- If a component has no readable label, assign a unique ID
  and explain that assignment in "uncertainties".
- Supply labels and ground symbols are not source components.
- Include a battery or voltage source as a component only
  if its symbol is explicitly drawn.
- Record unclear or unresolved details as strings in "uncertainties".
- Do not guess missing connections.
- Do not calculate voltages or suggest changes.
"""


def build_payload(image, model):
    mime = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
    }.get(image.suffix.lower())

    if not mime:
        raise ValueError("Use a PNG, JPG, JPEG, or WebP image.")

    if not image.is_file():
        raise ValueError(f"Image not found: {image}")

    if image.stat().st_size > 10 * 1024 * 1024:
        raise ValueError("Use an image smaller than 10 MB.")

    encoded = base64.b64encode(image.read_bytes()).decode("ascii")

    return {
        "model": model,
        "input": [
            {
                "role": "user",
                "content": [
                    {"type": "input_text", "text": PROMPT},
                    {
                        "type": "input_image",
                        "image_url": f"data:{mime};base64,{encoded}",
                    },
                ],
            }
        ],
        "stream": False,
        "max_output_tokens": 8192,
        "reasoning": {"effort": "medium"},
    }


def extract_text(data):
    return "\n".join(
        part["text"]
        for item in data.get("output", [])
        if item.get("type") == "message"
        for part in item.get("content", [])
        if part.get("type") == "output_text" and part.get("text")
    )


def validate_structure(circuit):
    """Check JSON format and references, not electrical correctness."""

    def require(condition, message):
        if not condition:
            raise ValueError(message)

    require(isinstance(circuit, dict), "Expected a JSON object.")

    for field in (
        "components",
        "nodes",
        "supply_labels",
        "ground_nodes",
        "uncertainties",
    ):
        require(
            isinstance(circuit.get(field), list),
            f"'{field}' must be a list.",
        )

    require(
        all(isinstance(item, str) for item in circuit["uncertainties"]),
        "Uncertainties must be text strings.",
    )

    node_ids = set()

    for node in circuit["nodes"]:
        require(isinstance(node, dict), "Each node must be an object.")

        node_id = node.get("id")
        require(
            isinstance(node_id, str) and bool(node_id.strip()),
            "Each node needs a non-empty ID.",
        )
        require(node_id not in node_ids, f"Duplicate node: {node_id}")
        node_ids.add(node_id)

        require(
            isinstance(node.get("labels"), list)
            and all(isinstance(label, str) for label in node["labels"]),
            f"Node {node_id} needs a list of text labels.",
        )

    component_ids = set()

    for component in circuit["components"]:
        require(
            isinstance(component, dict),
            "Each component must be an object.",
        )

        component_id = component.get("id")
        require(
            isinstance(component_id, str) and bool(component_id.strip()),
            "Each component needs a non-empty ID.",
        )
        require(
            component_id not in component_ids,
            f"Duplicate component: {component_id}",
        )
        component_ids.add(component_id)

        require(
            isinstance(component.get("type"), str)
            and bool(component["type"].strip()),
            f"{component_id}: missing component type.",
        )
        require(
            "value" in component and "unit" in component,
            f"{component_id}: missing value or unit field.",
        )
        require(
            component["value"] is None
            or type(component["value"]) in (int, float),
            f"{component_id}: value must be a number or null.",
        )
        require(
            component["unit"] is None
            or isinstance(component["unit"], str),
            f"{component_id}: unit must be text or null.",
        )

        terminals = component.get("nodes")
        require(
            isinstance(terminals, list) and bool(terminals),
            f"{component_id}: missing terminal nodes.",
        )

        if component["type"].lower() == "resistor":
            require(
                len(terminals) == 2,
                f"{component_id}: a resistor needs two terminal entries.",
            )

        for node_id in terminals:
            require(
                node_id is None
                or (isinstance(node_id, str) and node_id in node_ids),
                f"{component_id}: unknown terminal node.",
            )

        if (
            None in terminals
            or component["value"] is None
            or component["unit"] is None
        ):
            require(
                bool(circuit["uncertainties"]),
                "Explain unresolved fields in uncertainties.",
            )

    for label in circuit["supply_labels"]:
        require(isinstance(label, dict), "Invalid supply label.")
        require(
            isinstance(label.get("text"), str),
            "Supply label needs text.",
        )

        node_id = label.get("node")
        require(
            isinstance(node_id, str) and node_id in node_ids,
            "Supply label references an unknown node.",
        )

    for node_id in circuit["ground_nodes"]:
        require(
            isinstance(node_id, str) and node_id in node_ids,
            "Ground references an unknown node.",
        )


def reject_nonfinite(value):
    raise ValueError(f"Invalid JSON number: {value}")


def save_json(path, data):
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False),
        encoding="utf-8",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path, help="Path to the circuit image")
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Check the local image without calling the API",
    )
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    model = os.environ["READER_MODEL"]

    try:
        payload = build_payload(args.image, model)

        if args.check_only:
            print("Image loaded. Local check passed; no API request sent.")
            return 0

        key = os.getenv("MODEL_API_KEY", "").strip()
        if not key or key == "YOUR_API_KEY":
            raise ValueError("Set MODEL_API_KEY in your local .env file.")

        print(f"Sending image to {model}. Waiting for response...")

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
            print(f"API request failed (HTTP {response.status_code}).")
            print("Check your key, model access, credits, and Meta dashboard.")
            return 1

        data = response.json()

        if not isinstance(data, dict):
            raise ValueError("Unexpected API response format.")

        if data.get("error") or data.get("status") in ("failed", "incomplete"):
            print("API returned a failed or incomplete response.")
            return 1

        answer = extract_text(data)
        if not answer.strip():
            raise ValueError("No answer text returned.")

        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        folder = ROOT / "outputs" / stamp
        folder.mkdir(parents=True)

        # Keep the raw response even if JSON validation fails.
        (folder / "answer.txt").write_text(answer, encoding="utf-8")
        save_json(folder / "response.json", data)
        save_json(
            folder / "request_info.json",
            {
                "model": model,
                "image_name": args.image.name,
                "prompt": PROMPT,
                "note": "AI interpretation only; not verified or simulated.",
            },
        )

        try:
            circuit = json.loads(answer, parse_constant=reject_nonfinite)
            validate_structure(circuit)
        except ValueError as exc:
            print(f"JSON check failed: {exc}")
            print(f"Raw response saved to: {folder}")
            print("No circuit.json created.")
            return 1

        save_json(folder / "circuit.json", circuit)

        print("\n" + json.dumps(circuit, indent=2, ensure_ascii=False))
        print(f"\nSaved to: {folder}")
        print("JSON structure passed. Circuit interpretation NOT verified.")
        return 0

    except requests.RequestException:
        print("Network/API response error. Retry manually.")
        return 1
    except (ValueError, OSError) as exc:
        print(f"Error: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
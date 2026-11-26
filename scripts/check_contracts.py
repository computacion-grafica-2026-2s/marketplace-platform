#!/usr/bin/env python3
"""Validate the OpenAPI draft and the CAD contract JSON Schemas.

1. docs/phase3/openapi-draft.yaml against the OpenAPI 3.0.x spec (openapi-spec-validator).
2. docs/phase3/cad-contract/*.schema.json are valid JSON Schema Draft 2020-12 (check_schema).
3. Every example in examples.json: "valid" must be accepted, "invalid" must be rejected.
Usage: python3 scripts/check_contracts.py [repo_root]
"""
import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from openapi_spec_validator import validate
from openapi_spec_validator.readers import read_from_filename


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    errors = []

    api = root / "docs/phase3/openapi-draft.yaml"
    try:
        spec, _ = read_from_filename(str(api))
        validate(spec)
        print(f"ok: {api.relative_to(root)} (openapi {spec.get('openapi')})")
    except Exception as exc:  # noqa: BLE001 - report any validator failure
        errors.append(f"OpenAPI {api.relative_to(root)}: {type(exc).__name__}: {exc}")

    contract = root / "docs/phase3/cad-contract"
    schemas = {}
    for path in sorted(contract.glob("*.schema.json")):
        name = path.name[: -len(".schema.json")]
        schema = json.loads(path.read_text(encoding="utf-8"))
        try:
            Draft202012Validator.check_schema(schema)
            schemas[name] = Draft202012Validator(schema)
            print(f"ok: {path.relative_to(root)} is a valid Draft 2020-12 schema")
        except SchemaError as exc:
            errors.append(f"schema {path.relative_to(root)}: {exc.message}")

    examples = json.loads((contract / "examples.json").read_text(encoding="utf-8"))
    for name, cases in examples.items():
        validator = schemas.get(name)
        if validator is None:
            errors.append(f"examples.json: no schema '{name}.schema.json' for examples '{name}'")
            continue
        for i, payload in enumerate(cases.get("valid", [])):
            errs = sorted(validator.iter_errors(payload), key=lambda e: list(e.path))
            if errs:
                errors.append(f"examples.json {name} valid[{i}] was REJECTED: {errs[0].message}")
        for i, case in enumerate(cases.get("invalid", [])):
            if not validator.is_valid(case["payload"]):
                continue
            errors.append(f"examples.json {name} invalid[{i}] ({case.get('reason')}) was ACCEPTED")
        print(f"checked examples '{name}': {len(cases.get('valid', []))} valid, {len(cases.get('invalid', []))} invalid")

    for e in errors:
        print("FAIL:", e)
    print(f"{len(errors)} problem(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())

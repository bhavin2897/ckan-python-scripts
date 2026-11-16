#!/usr/bin/env python3

import json
import os
import tempfile
import time
from pathlib import Path

import ckanapi


# Configuration
CKAN_URL = os.environ["CKAN_URL"]
CKAN_API_TOKEN = os.environ["CKAN_API_TOKEN"]
DATAPACKAGE_PATH = Path(
    os.environ["DATAPACKAGE_PATH"]
).expanduser().resolve()

ORGANIZATION_ID = "massbank"

# Use IMPORT_LIMIT=10 for the first test.
# Use IMPORT_LIMIT=0 for all records.
IMPORT_LIMIT = int(
    os.environ.get("IMPORT_LIMIT", "0")
)

MAX_RETRIES = int(
    os.environ.get("MAX_RETRIES", "3")
)

REQUEST_DELAY = float(
    os.environ.get("REQUEST_DELAY", "0.2")
)

SUCCESS_FILE = DATAPACKAGE_PATH.with_suffix(
    ".import-success.jsonl"
)

FAILURE_FILE = DATAPACKAGE_PATH.with_suffix(
    ".import-failures.jsonl"
)


def normalize_identifier(value):
    return str(value or "").strip().upper()


def append_jsonl(path, record):
    with path.open("a", encoding="utf-8") as output:
        output.write(
            json.dumps(record, ensure_ascii=False)
            + "\n"
        )


def load_successful_identifiers():
    successful = set()

    if not SUCCESS_FILE.exists():
        return successful

    with SUCCESS_FILE.open(encoding="utf-8") as source:
        for line in source:
            line = line.strip()

            if not line:
                continue

            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue

            identifier = normalize_identifier(
                record.get("identifier")
            )

            if identifier:
                successful.add(identifier)

    return successful


def load_and_pair_records():
    with DATAPACKAGE_PATH.open(
        encoding="utf-8"
    ) as source:
        records = json.load(source)

    if not isinstance(records, list):
        raise RuntimeError(
            "The JSON must contain a top-level array."
        )

    grouped = {}

    for record in records:
        if not isinstance(record, dict):
            continue

        identifier = normalize_identifier(
            record.get("identifier")
        )

        if not identifier:
            continue

        pair = grouped.setdefault(
            identifier,
            {
                "original_identifier": (
                    record.get("identifier")
                ),
                "dataset": None,
                "chemical_substance": None,
            },
        )

        record_type = record.get("@type")

        if record_type == "Dataset":
            if pair["dataset"] is not None:
                raise RuntimeError(
                    f"Duplicate Dataset: {identifier}"
                )

            pair["dataset"] = record

        elif record_type == "ChemicalSubstance":
            if (
                pair["chemical_substance"]
                is not None
            ):
                raise RuntimeError(
                    "Duplicate ChemicalSubstance: "
                    f"{identifier}"
                )

            pair["chemical_substance"] = record

    valid_pairs = []
    invalid_pairs = []

    for identifier, pair in grouped.items():
        if pair["dataset"] is None:
            invalid_pairs.append(
                {
                    "identifier": identifier,
                    "error": "Dataset object missing",
                }
            )
            continue

        if pair["chemical_substance"] is None:
            invalid_pairs.append(
                {
                    "identifier": identifier,
                    "error": (
                        "ChemicalSubstance object missing"
                    ),
                }
            )
            continue

        valid_pairs.append(
            {
                "identifier": identifier,
                "original_identifier": (
                    pair["original_identifier"]
                ),
                "objects": [
                    pair["dataset"],
                    pair["chemical_substance"],
                ],
            }
        )

    valid_pairs.sort(
        key=lambda item: item["identifier"]
    )

    return valid_pairs, invalid_pairs


def import_pair(ckan, pair):
    temporary_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            suffix=".json",
            prefix="massbank_pair_",
            delete=False,
        ) as temporary_file:
            json.dump(
                pair["objects"],
                temporary_file,
                ensure_ascii=False,
            )

            temporary_path = temporary_file.name

        last_error = None

        for attempt in range(
            1,
            MAX_RETRIES + 1,
        ):
            try:
                with open(
                    temporary_path,
                    "rb",
                ) as upload:
                    response = (
                        ckan.action
                        .package_create_from_datapackage(
                            owner_org=ORGANIZATION_ID,
                            upload=upload,
                        )
                    )

                if not response:
                    raise RuntimeError(
                        "The CKAN action returned "
                        "an empty response."
                    )

                return response

            except Exception as error:
                last_error = error

                print(
                    f"Attempt {attempt}/"
                    f"{MAX_RETRIES} failed: {error}"
                )

                if attempt < MAX_RETRIES:
                    time.sleep(attempt * 2)

        raise last_error

    finally:
        if (
            temporary_path
            and os.path.exists(temporary_path)
        ):
            os.remove(temporary_path)


def main():
    if not DATAPACKAGE_PATH.is_file():
        raise FileNotFoundError(
            f"JSON file not found: "
            f"{DATAPACKAGE_PATH}"
        )

    print(f"CKAN: {CKAN_URL}")
    print(f"JSON: {DATAPACKAGE_PATH}")

    pairs, invalid_pairs = (
        load_and_pair_records()
    )

    print(f"Valid pairs: {len(pairs):,}")
    print(f"Invalid pairs: {len(invalid_pairs):,}")

    if invalid_pairs:
        invalid_file = (
            DATAPACKAGE_PATH.with_suffix(
                ".invalid-pairs.json"
            )
        )

        with invalid_file.open(
            "w",
            encoding="utf-8",
        ) as output:
            json.dump(
                invalid_pairs,
                output,
                ensure_ascii=False,
                indent=2,
            )

        raise RuntimeError(
            "Invalid Dataset/ChemicalSubstance "
            f"pairs found. See {invalid_file}"
        )

    if IMPORT_LIMIT > 0:
        pairs = pairs[:IMPORT_LIMIT]

    print(
        "Pairs selected: "
        f"{len(pairs):,}"
    )

    successful_identifiers = (
        load_successful_identifiers()
    )

    ckan = ckanapi.RemoteCKAN(
        CKAN_URL,
        apikey=CKAN_API_TOKEN,
    )

    counters = {
        "selected": len(pairs),
        "already_completed": 0,
        "imported": 0,
        "failed": 0,
    }

    start_time = time.time()

    for index, pair in enumerate(
        pairs,
        start=1,
    ):
        identifier = pair["identifier"]
        original_identifier = (
            pair["original_identifier"]
        )

        print(
            f"\n[{index}/{len(pairs)}] "
            f"Importing {original_identifier}"
        )

        if identifier in successful_identifiers:
            print(
                "Skipping: already recorded "
                "as successful."
            )

            counters["already_completed"] += 1
            continue

        try:
            response = import_pair(
                ckan,
                pair,
            )

            package_ids = [
                package.get("id")
                for package in response
                if isinstance(package, dict)
            ]

            append_jsonl(
                SUCCESS_FILE,
                {
                    "identifier": (
                        original_identifier
                    ),
                    "package_ids": package_ids,
                },
            )

            successful_identifiers.add(
                identifier
            )

            counters["imported"] += 1

            print(
                "Import successful: "
                f"{package_ids}"
            )

        except Exception as error:
            counters["failed"] += 1

            append_jsonl(
                FAILURE_FILE,
                {
                    "identifier": (
                        original_identifier
                    ),
                    "error": str(error),
                },
            )

            print(f"Import failed: {error}")

        time.sleep(REQUEST_DELAY)

    elapsed = time.time() - start_time

    print("\nFinished")
    print("--------")

    for name, value in counters.items():
        print(f"{name}: {value:,}")

    print(f"Time taken: {elapsed:.2f} seconds")
    print(f"Success log: {SUCCESS_FILE}")
    print(f"Failure log: {FAILURE_FILE}")


if __name__ == "__main__":
    try:
        main()

    except KeyboardInterrupt:
        print("\nImport interrupted by user.")

    except Exception as error:
        print(f"\nFatal error: {error}")
        raise
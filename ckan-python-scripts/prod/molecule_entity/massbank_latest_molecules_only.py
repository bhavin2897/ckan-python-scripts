#!/usr/bin/env python3

import argparse
import getpass
import json
import os
import random
import sys
import time
from pathlib import Path

from ckanapi import RemoteCKAN


def parse_arguments():
    parser = argparse.ArgumentParser(
        description=(
            "Create or reuse CKAN molecule packages and connect them "
            "to MassBank datasets from a Schema.org JSON file."
        )
    )

    parser.add_argument(
        "json_file",
        help=(
            "JSON file containing MassBank Dataset and "
            "ChemicalSubstance pairs"
        ),
    )

    parser.add_argument(
        "--ckan-url",
        default=os.environ.get("CKAN_URL"),
        help="CKAN URL; defaults to CKAN_URL",
    )

    parser.add_argument(
        "--organization",
        default="massbank",
        help="Expected CKAN organization name; default: massbank",
    )

    parser.add_argument(
        "--relation-type",
        default="related_to",
        help="CKAN relationship type; default: related_to",
    )

    parser.add_argument(
        "--delay",
        type=float,
        default=0.2,
        help="Delay between records; default: 0.2 seconds",
    )

    parser.add_argument(
        "--max-retries",
        type=int,
        default=3,
        help="Maximum retries for CKAN operations; default: 3",
    )

    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Check everything without creating molecules or relationships",
    )

    return parser.parse_args()


def get_api_token():
    token = os.environ.get("CKAN_API_TOKEN")

    if token:
        return token

    return getpass.getpass("CKAN API token: ")


def normalize_identifier(value):
    return str(value or "").strip().upper()


def package_id_from_identifier(identifier):
    return str(identifier).strip().lower()


def clean_string(value):
    if value is None:
        return None

    value = str(value).strip()

    return value or None


def as_list(value):
    if value is None:
        return []

    if isinstance(value, list):
        return value

    return [value]


def clean_string_list(value):
    result = []
    seen = set()

    for item in as_list(value):
        item = clean_string(item)

        if not item:
            continue

        normalized = item.casefold()

        if normalized in seen:
            continue

        seen.add(normalized)
        result.append(item)

    return result


def append_jsonl(path, payload):
    with path.open("a", encoding="utf-8") as output:
        output.write(
            json.dumps(payload, ensure_ascii=False) + "\n"
        )


def load_successful_dataset_ids(path):
    successful = set()

    if not path.exists():
        return successful

    with path.open(encoding="utf-8") as source:
        for line in source:
            line = line.strip()

            if not line:
                continue

            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue

            dataset_id = record.get("dataset_id")

            if dataset_id:
                successful.add(dataset_id)

    return successful


def load_massbank_records(json_path):
    """
    Load and pair Dataset and ChemicalSubstance objects by identifier.
    """
    with open(json_path, encoding="utf-8") as source:
        records = json.load(source)

    if not isinstance(records, list):
        raise RuntimeError(
            "The input JSON must contain a top-level array."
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
                "identifier": record.get("identifier"),
                "dataset": None,
                "chemical_substance": None,
            },
        )

        record_type = record.get("@type")

        if record_type == "Dataset":
            if pair["dataset"] is not None:
                raise RuntimeError(
                    f"Duplicate Dataset object: {identifier}"
                )

            pair["dataset"] = record

        elif record_type == "ChemicalSubstance":
            if pair["chemical_substance"] is not None:
                raise RuntimeError(
                    f"Duplicate ChemicalSubstance object: "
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
                    "error": "missing Dataset object",
                }
            )
            continue

        if pair["chemical_substance"] is None:
            invalid_pairs.append(
                {
                    "identifier": identifier,
                    "error": "missing ChemicalSubstance object",
                }
            )
            continue

        valid_pairs.append(pair)

    valid_pairs.sort(
        key=lambda item: normalize_identifier(
            item["identifier"]
        )
    )

    return valid_pairs, invalid_pairs


def extract_molecular_entity(chemical_substance):
    parts = as_list(
        chemical_substance.get("hasBioChemEntityPart")
    )

    for part in parts:
        if (
            isinstance(part, dict)
            and part.get("@type") == "MolecularEntity"
        ):
            return part

    for part in parts:
        if isinstance(part, dict):
            return part

    return {}


def build_source_molecule_data(pair):
    chemical = pair["chemical_substance"]
    molecular_entity = extract_molecular_entity(chemical)

    alternate_names = clean_string_list(
        chemical.get("alternateName")
    )

    molecular_name = clean_string(
        molecular_entity.get("name")
    )

    chemical_name = clean_string(
        chemical.get("name")
    )

    inchi = clean_string(
        molecular_entity.get("inChI")
    )

    inchi_key = clean_string(
        molecular_entity.get("inChIKey")
    )

    smiles = clean_string(
        molecular_entity.get("smiles")
    )

    mol_formula = (
        clean_string(
            molecular_entity.get("molecularFormula")
        )
        or clean_string(
            chemical.get("chemicalComposition")
        )
    )

    exactmass = clean_string(
        molecular_entity.get(
            "monoisotopicMolecularWeight"
        )
    )

    if len(alternate_names) > 1:
        title = alternate_names[1]
    elif molecular_name:
        title = molecular_name
    elif chemical_name:
        title = chemical_name
    elif alternate_names:
        title = alternate_names[0]
    elif inchi_key:
        title = inchi_key
    else:
        title = "Unknown molecule"

    return {
        "inchi": inchi,
        "inchi_key": inchi_key,
        "smiles": smiles,
        "mol_formula": mol_formula,
        "exactmass": exactmass,
        "title": title,
        "alternate_name": alternate_names,
    }


def call_with_retry(
    description,
    function,
    max_retries,
    **kwargs,
):
    last_error = None

    for attempt in range(1, max_retries + 1):
        try:
            return function(**kwargs)

        except Exception as error:
            last_error = error

            print(
                f"{description} failed "
                f"({attempt}/{max_retries}): {error}"
            )

            if attempt < max_retries:
                time.sleep(attempt * 2)

    raise last_error


def get_package(ckan, package_id):
    try:
        return ckan.action.package_show(id=package_id)
    except Exception:
        return None


def find_molecule_by_inchi_key(ckan, inchi_key):
    normalized_key = normalize_identifier(inchi_key)

    search_queries = [
        f'inchi_key:"{inchi_key}"',
        inchi_key,
    ]

    checked_ids = set()

    for query in search_queries:
        try:
            response = ckan.action.package_search(
                q=query,
                fq="type:molecule",
                rows=20,
            )
        except Exception as error:
            print(
                f"Molecule search failed for "
                f"{inchi_key}: {error}"
            )
            continue

        for molecule in response.get("results", []):
            molecule_id = molecule.get("id")

            if not molecule_id:
                continue

            if molecule_id in checked_ids:
                continue

            checked_ids.add(molecule_id)

            result_key = normalize_identifier(
                molecule.get("inchi_key")
            )

            if result_key == normalized_key:
                return molecule

    return None


def generate_unique_molecule_id(ckan):
    for _ in range(1000):
        molecule_id = (
            f"nfdi4chem-mol"
            f"{random.randint(1000, 999999999)}"
        )

        if get_package(ckan, molecule_id) is None:
            return molecule_id

    raise RuntimeError(
        "Could not generate a unique molecule ID."
    )


def create_molecule(
    ckan,
    molecule_data,
    dry_run,
    max_retries,
):
    molecule_id = generate_unique_molecule_id(ckan)

    metadata = {
        "type": "molecule",
        "name": molecule_id,
        "title": (
            molecule_data.get("title")
            or molecule_data.get("inchi_key")
            or molecule_id
        ),
    }

    for field in (
        "inchi",
        "inchi_key",
        "smiles",
        "mol_formula",
        "exactmass",
    ):
        value = molecule_data.get(field)

        if value not in (None, ""):
            metadata[field] = value

    alternate_names = (
        molecule_data.get("alternate_name") or []
    )

    if alternate_names:
        metadata["alternate_name"] = alternate_names

    if dry_run:
        print(
            f"DRY RUN: would create molecule "
            f"{molecule_id}"
        )

        return {
            **metadata,
            "id": molecule_id,
            "_dry_run": True,
        }

    return call_with_retry(
        f"Creating molecule {molecule_id}",
        ckan.action.package_create,
        max_retries,
        **metadata,
    )


def normalize_package_reference(value):
    if isinstance(value, dict):
        return (
            value.get("id")
            or value.get("name")
            or value.get("title")
        )

    return value


def get_relationships(ckan, package_id):
    try:
        return ckan.action.package_relationships_list(
            id=package_id
        )
    except Exception as error:
        print(
            f"Could not read relationships for "
            f"{package_id}: {error}"
        )

        return []


def relationship_exists(
    ckan,
    dataset_id,
    molecule_id,
    relation_type,
):
    relationships = get_relationships(
        ckan,
        dataset_id,
    )

    for relationship in relationships:
        subject = normalize_package_reference(
            relationship.get("subject")
            or relationship.get("subject_id")
        )

        object_id = normalize_package_reference(
            relationship.get("object")
            or relationship.get("object_id")
        )

        existing_type = (
            relationship.get("type")
            or relationship.get("relation_type")
        )

        same_direction = (
            subject == dataset_id
            and object_id == molecule_id
        )

        reverse_direction = (
            subject == molecule_id
            and object_id == dataset_id
        )

        if not (same_direction or reverse_direction):
            continue

        if (
            existing_type
            and existing_type != relation_type
        ):
            continue

        return True

    return False


def create_relationship(
    ckan,
    dataset_id,
    molecule_id,
    relation_type,
    dry_run,
    max_retries,
):
    if relationship_exists(
        ckan,
        dataset_id,
        molecule_id,
        relation_type,
    ):
        print(
            f"Relationship already exists: "
            f"{dataset_id} -> {molecule_id}"
        )

        return "existing"

    if dry_run:
        print(
            f"DRY RUN: would create relationship "
            f"{dataset_id} -> {molecule_id}"
        )

        return "dry-run"

    call_with_retry(
        (
            f"Creating relationship "
            f"{dataset_id} -> {molecule_id}"
        ),
        ckan.action.relationship_relation_create,
        max_retries,
        subject_id=dataset_id,
        object_id=molecule_id,
        relation_type=relation_type,
    )

    if not relationship_exists(
        ckan,
        dataset_id,
        molecule_id,
        relation_type,
    ):
        raise RuntimeError(
            "Relationship creation returned successfully, "
            "but the relationship could not be verified."
        )

    print(
        f"Created relationship: "
        f"{dataset_id} -> {molecule_id}"
    )

    return "created"


def reindex_package(ckan, package_id):
    try:
        ckan.action.package_patch(id=package_id)
    except Exception as error:
        print(
            f"Warning: reindexing failed for "
            f"{package_id}: {error}"
        )


def ensure_dataset_has_molecule(
    ckan,
    dataset,
    source_data,
    relation_type,
    dry_run,
    max_retries,
):
    dataset_id = dataset["id"]

    inchi_key = (
        clean_string(dataset.get("inchi_key"))
        or clean_string(source_data.get("inchi_key"))
    )

    if not inchi_key:
        raise RuntimeError("Missing InChIKey.")

    molecule = find_molecule_by_inchi_key(
        ckan,
        inchi_key,
    )

    if molecule:
        molecule_id = molecule["id"]
        molecule_status = "existing"

        print(
            f"Found molecule {molecule_id} "
            f"for {inchi_key}"
        )
    else:
        molecule_data = {
            **source_data,
            "inchi": (
                clean_string(dataset.get("inchi"))
                or source_data.get("inchi")
            ),
            "inchi_key": inchi_key,
            "smiles": (
                clean_string(dataset.get("smiles"))
                or source_data.get("smiles")
            ),
            "mol_formula": (
                clean_string(dataset.get("mol_formula"))
                or source_data.get("mol_formula")
            ),
            "exactmass": (
                clean_string(dataset.get("exactmass"))
                or source_data.get("exactmass")
            ),
        }

        molecule = create_molecule(
            ckan,
            molecule_data,
            dry_run,
            max_retries,
        )

        molecule_id = molecule["id"]

        if dry_run:
            molecule_status = "would-create"
        else:
            molecule_status = "created"

        print(
            f"Molecule status: {molecule_status} "
            f"{molecule_id}"
        )

    relationship_status = create_relationship(
        ckan,
        dataset_id,
        molecule_id,
        relation_type,
        dry_run,
        max_retries,
    )

    if not dry_run:
        reindex_package(ckan, dataset_id)
        reindex_package(ckan, molecule_id)

    return {
        "dataset_id": dataset_id,
        "molecule_id": molecule_id,
        "inchi_key": inchi_key,
        "molecule_status": molecule_status,
        "relationship_status": relationship_status,
    }


def process_massbank_file(
    ckan,
    json_path,
    organization_name,
    relation_type,
    dry_run,
    delay,
    max_retries,
):
    pairs, invalid_pairs = load_massbank_records(
        json_path
    )

    success_file = json_path.with_suffix(
        ".molecule-success.jsonl"
    )

    failure_file = json_path.with_suffix(
        ".molecule-failures.jsonl"
    )

    print(
        f"Valid Dataset/ChemicalSubstance pairs: "
        f"{len(pairs):,}"
    )

    print(f"Invalid pairs: {len(invalid_pairs):,}")
    print(f"Dry run: {dry_run}")

    if invalid_pairs:
        invalid_file = json_path.with_suffix(
            ".invalid-pairs.json"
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

        print(
            f"Invalid-pair report: {invalid_file}"
        )

    successful_ids = load_successful_dataset_ids(
        success_file
    )

    counters = {
        "records_in_file": len(pairs),
        "already_completed": 0,
        "checked": 0,
        "not_in_ckan": 0,
        "created_or_linked": 0,
        "failed": 0,
    }

    for position, pair in enumerate(
        pairs,
        start=1,
    ):
        identifier = pair["identifier"]
        dataset_id = package_id_from_identifier(
            identifier
        )

        print(
            f"\n[{position}/{len(pairs)}] "
            f"{identifier} -> {dataset_id}"
        )

        if (
            not dry_run
            and dataset_id in successful_ids
        ):
            print(
                "Skipping: already recorded as successful."
            )

            counters["already_completed"] += 1
            continue

        counters["checked"] += 1

        dataset = get_package(
            ckan,
            dataset_id,
        )

        if dataset is None:
            error = "Dataset is not available in CKAN."

            print(f"Skipping: {error}")
            counters["not_in_ckan"] += 1

            append_jsonl(
                failure_file,
                {
                    "identifier": identifier,
                    "dataset_id": dataset_id,
                    "error": error,
                },
            )

            continue

        if dataset.get("type") != "dataset":
            error = (
                f"Unexpected package type: "
                f"{dataset.get('type')}"
            )

            print(f"Failure: {error}")
            counters["failed"] += 1

            append_jsonl(
                failure_file,
                {
                    "identifier": identifier,
                    "dataset_id": dataset_id,
                    "error": error,
                },
            )

            continue

        organization = dataset.get(
            "organization"
        ) or {}

        if (
            organization.get("name")
            != organization_name
        ):
            error = (
                f"Package is not owned by "
                f"{organization_name}."
            )

            print(f"Failure: {error}")
            counters["failed"] += 1

            append_jsonl(
                failure_file,
                {
                    "identifier": identifier,
                    "dataset_id": dataset_id,
                    "error": error,
                },
            )

            continue

        source_data = build_source_molecule_data(
            pair
        )

        try:
            result = ensure_dataset_has_molecule(
                ckan,
                dataset,
                source_data,
                relation_type,
                dry_run,
                max_retries,
            )

            counters["created_or_linked"] += 1

            print(
                "Completed: "
                f"molecule={result['molecule_id']}, "
                f"molecule_status="
                f"{result['molecule_status']}, "
                f"relationship="
                f"{result['relationship_status']}"
            )

            if not dry_run:
                append_jsonl(
                    success_file,
                    {
                        "identifier": identifier,
                        **result,
                    },
                )

        except Exception as error:
            counters["failed"] += 1

            print(f"Failure: {error}")

            append_jsonl(
                failure_file,
                {
                    "identifier": identifier,
                    "dataset_id": dataset_id,
                    "error": str(error),
                },
            )

        time.sleep(delay)

    print("\nFinished")
    print("--------")

    for name, value in counters.items():
        print(f"{name}: {value:,}")

    if not dry_run:
        print(f"Success log: {success_file}")
        print(f"Failure log: {failure_file}")


def main():
    args = parse_arguments()

    json_path = Path(
        args.json_file
    ).expanduser().resolve()

    if not json_path.is_file():
        raise FileNotFoundError(
            f"JSON file not found: {json_path}"
        )

    if not args.ckan_url:
        raise RuntimeError(
            "Set CKAN_URL or provide --ckan-url."
        )

    api_token = get_api_token()

    if not api_token:
        raise RuntimeError(
            "A CKAN API token is required."
        )

    ckan = RemoteCKAN(
        args.ckan_url,
        apikey=api_token,
    )

    print(f"CKAN: {args.ckan_url}")
    print(f"JSON: {json_path}")
    print(f"Organization: {args.organization}")
    print(f"Relation type: {args.relation_type}")

    process_massbank_file(
        ckan=ckan,
        json_path=json_path,
        organization_name=args.organization,
        relation_type=args.relation_type,
        dry_run=args.dry_run,
        delay=args.delay,
        max_retries=args.max_retries,
    )


if __name__ == "__main__":
    try:
        main()

    except KeyboardInterrupt:
        print("\nInterrupted by user.")
        sys.exit(130)

    except Exception as error:
        print(f"\nFatal error: {error}")
        sys.exit(1)
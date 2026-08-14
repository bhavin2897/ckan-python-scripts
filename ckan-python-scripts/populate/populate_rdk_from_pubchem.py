#!/usr/bin/env python3

import argparse
import logging
import re
import sys
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional
from urllib.parse import quote

import psycopg2
import psycopg2.extras
import requests


PUBCHEM_BASE_URL = "https://pubchem.ncbi.nlm.nih.gov/rest/pug"

# Keep below PubChem's stated maximum of 5 requests/second.
REQUEST_DELAY_SECONDS = 0.30
MAX_RETRIES = 5

INCHIKEY_PATTERN = re.compile(
    r"^[A-Z]{14}-[A-Z]{10}-[A-Z]$",
    flags=re.IGNORECASE,
)


@dataclass
class PubChemCompound:
    cid: str
    inchi_key: str
    inchi: str
    smiles: str
    molecular_formula: Optional[str]
    exact_mass: Optional[float]
    iupac_name: Optional[str]
    synonyms: List[str]


class PubChemNotFound(Exception):
    """Raised when PubChem has no compound for an InChIKey."""


class PubChemClient:
    def __init__(self) -> None:
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": (
                    "NFDI4Chem-RDKit-Migration/1.0 "
                    "(PubChem data enrichment script)"
                ),
                "Accept": "application/json",
            }
        )

    def get_json(self, url: str) -> Dict[str, Any]:
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                response = self.session.get(url, timeout=45)

                if response.status_code == 404:
                    raise PubChemNotFound(url)

                if response.status_code in (429, 500, 502, 503, 504):
                    wait_seconds = min(2 ** attempt, 30)

                    logging.warning(
                        "PubChem returned HTTP %s. Retry %s/%s in %s seconds.",
                        response.status_code,
                        attempt,
                        MAX_RETRIES,
                        wait_seconds,
                    )

                    time.sleep(wait_seconds)
                    continue

                response.raise_for_status()

                # PubChem can occasionally return HTML for a temporary error.
                content_type = response.headers.get("Content-Type", "")
                if "json" not in content_type.lower():
                    raise RuntimeError(
                        f"Expected JSON but received Content-Type {content_type!r}"
                    )

                return response.json()

            except PubChemNotFound:
                raise

            except (
                requests.RequestException,
                ValueError,
                RuntimeError,
            ) as exc:
                if attempt == MAX_RETRIES:
                    raise RuntimeError(
                        f"PubChem request failed after {MAX_RETRIES} attempts: {exc}"
                    ) from exc

                wait_seconds = min(2 ** attempt, 30)
                logging.warning(
                    "Request failed: %s. Retry %s/%s in %s seconds.",
                    exc,
                    attempt,
                    MAX_RETRIES,
                    wait_seconds,
                )
                time.sleep(wait_seconds)

        raise RuntimeError("Unexpected PubChem retry failure")

    def fetch_compound(self, inchi_key: str) -> PubChemCompound:
        encoded_key = quote(inchi_key, safe="")

        # IsomericSMILES retains stereochemistry where available.
        properties = ",".join(
            [
                "CID",
                "CanonicalSMILES",
                "IsomericSMILES",
                "InChI",
                "InChIKey",
                "MolecularFormula",
                "ExactMass",
                "IUPACName",
            ]
        )

        property_url = (
            f"{PUBCHEM_BASE_URL}/compound/inchikey/{encoded_key}"
            f"/property/{properties}/JSON"
        )

        property_data = self.get_json(property_url)

        rows = (
            property_data
            .get("PropertyTable", {})
            .get("Properties", [])
        )

        if not rows:
            raise PubChemNotFound(inchi_key)

        # Normally an InChIKey resolves to one PubChem compound.
        row = rows[0]

        returned_key = str(row.get("InChIKey") or inchi_key).upper()
        inchi = row.get("InChI")

        # Prefer stereochemistry-preserving SMILES.
        smiles = (
            row.get("IsomericSMILES")
            or row.get("SMILES")
            or row.get("CanonicalSMILES")
            or row.get("ConnectivitySMILES")
        )

        cid = row.get("CID")

        if not cid:
            raise ValueError(f"PubChem returned no CID for {inchi_key}")

        if not inchi:
            raise ValueError(f"PubChem returned no InChI for {inchi_key}")

        if not smiles:
            raise ValueError(f"PubChem returned no usable SMILES for {inchi_key}")

        synonyms = self.fetch_synonyms(cid=str(cid))

        exact_mass_value = row.get("ExactMass")
        exact_mass = (
            float(exact_mass_value)
            if exact_mass_value not in (None, "")
            else None
        )

        return PubChemCompound(
            cid=str(cid),
            inchi_key=returned_key,
            inchi=str(inchi),
            smiles=str(smiles),
            molecular_formula=row.get("MolecularFormula"),
            exact_mass=exact_mass,
            iupac_name=row.get("IUPACName"),
            synonyms=synonyms,
        )

    def fetch_synonyms(self, cid: str) -> List[str]:
        synonyms_url = (
            f"{PUBCHEM_BASE_URL}/compound/cid/{quote(cid, safe='')}"
            f"/synonyms/JSON"
        )

        try:
            data = self.get_json(synonyms_url)
        except PubChemNotFound:
            return []

        information = (
            data
            .get("InformationList", {})
            .get("Information", [])
        )

        if not information:
            return []

        synonyms = information[0].get("Synonym", [])

        # Remove empty and repeated values while preserving order.
        cleaned: List[str] = []
        seen = set()

        for value in synonyms:
            name = str(value).strip()

            if not name:
                continue

            # PostgreSQL's unique constraint is case-sensitive, but storing
            # duplicate case variants usually adds little value.
            normalized = name.casefold()

            if normalized in seen:
                continue

            seen.add(normalized)
            cleaned.append(name)

        return cleaned


def normalize_inchi_key(value: Any) -> Optional[str]:
    if value is None:
        return None

    key = str(value).strip().upper()

    if not INCHIKEY_PATTERN.fullmatch(key):
        return None

    return key


def load_source_inchi_keys(
    connection,
    limit: Optional[int],
    start_after_id: Optional[int],
) -> List[Dict[str, Any]]:
    """
    Assumption:
        public.molecules contains:
            id
            inchi_key

    Change this query if the source InChIKey is stored elsewhere.
    """

    query = """
        SELECT
            id AS source_id,
            upper(trim(inchi_key)) AS inchi_key
        FROM public.molecules
        WHERE inchi_key IS NOT NULL
          AND trim(inchi_key) <> ''
          AND (%(start_after_id)s IS NULL OR id > %(start_after_id)s)
        ORDER BY id
    """

    parameters: Dict[str, Any] = {
        "start_after_id": start_after_id,
    }

    if limit is not None:
        query += "\nLIMIT %(limit)s"
        parameters["limit"] = limit

    with connection.cursor(
        cursor_factory=psycopg2.extras.RealDictCursor
    ) as cursor:
        cursor.execute(query, parameters)
        return list(cursor.fetchall())


def molecule_already_complete(connection, inchi_key: str) -> bool:
    """
    Returns true when the molecule and its fingerprint row already exist.

    This makes the migration restartable.
    """

    query = """
        SELECT EXISTS (
            SELECT 1
            FROM rdk.molecules m
            JOIN rdk.fingerprints f
              ON f.molecule_id = m.molecule_id
            WHERE upper(m.inchi_key) = upper(%s)
        )
    """

    with connection.cursor() as cursor:
        cursor.execute(query, (inchi_key,))
        return bool(cursor.fetchone()[0])


def upsert_molecule(
    connection,
    compound: PubChemCompound,
) -> int:
    """
    Insert or update the core molecule.

    Both `m` and `molecule` are populated with the same RDKit molecule because
    their intended semantic difference has not yet been defined.
    """

    query = """
        INSERT INTO rdk.molecules (
            m,
            molecule,
            canonical_smiles,
            inchi_key,
            inchi_code,
            mol_formula,
            exact_mass,
            pubchem_cid
        )
        VALUES (
            mol_from_smiles(%(smiles)s::cstring),
            mol_from_smiles(%(smiles)s::cstring),
            %(smiles)s,
            %(inchi_key)s,
            %(inchi)s,
            %(molecular_formula)s,
            %(exact_mass)s,
            %(cid)s
        )
        ON CONFLICT (inchi_code)
        DO UPDATE SET
            m = EXCLUDED.m,
            molecule = EXCLUDED.molecule,
            canonical_smiles = EXCLUDED.canonical_smiles,
            inchi_key = EXCLUDED.inchi_key,
            mol_formula = EXCLUDED.mol_formula,
            exact_mass = EXCLUDED.exact_mass,
            pubchem_cid = EXCLUDED.pubchem_cid
        RETURNING molecule_id
    """

    parameters = {
        "smiles": compound.smiles,
        "inchi_key": compound.inchi_key,
        "inchi": compound.inchi,
        "molecular_formula": compound.molecular_formula,
        "exact_mass": compound.exact_mass,
        "cid": compound.cid,
    }

    with connection.cursor() as cursor:
        cursor.execute(query, parameters)
        row = cursor.fetchone()

        if row is None:
            raise RuntimeError(
                f"Failed to return molecule_id for {compound.inchi_key}"
            )

        return int(row[0])


def upsert_name(
    connection,
    molecule_id: int,
    name: str,
    name_type: str,
    source: str = "PubChem",
) -> None:
    cleaned_name = name.strip()

    if not cleaned_name:
        return

    query = """
        INSERT INTO rdk.molecule_names (
            molecule_id,
            name,
            type,
            source
        )
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (molecule_id, name)
        DO UPDATE SET
            type = CASE
                WHEN rdk.molecule_names.type = 'synonym'
                     AND EXCLUDED.type <> 'synonym'
                THEN EXCLUDED.type
                ELSE rdk.molecule_names.type
            END,
            source = COALESCE(rdk.molecule_names.source, EXCLUDED.source)
    """

    with connection.cursor() as cursor:
        cursor.execute(
            query,
            (
                molecule_id,
                cleaned_name,
                name_type,
                source,
            ),
        )


def replace_pubchem_names(
    connection,
    molecule_id: int,
    compound: PubChemCompound,
    maximum_synonyms: Optional[int],
) -> int:
    """
    Replace only PubChem-sourced names.

    Names from CKAN, MassBank, Chemotion, or another source are preserved.
    """

    with connection.cursor() as cursor:
        cursor.execute(
            """
            DELETE FROM rdk.molecule_names
            WHERE molecule_id = %s
              AND source = 'PubChem'
            """,
            (molecule_id,),
        )

    inserted = 0

    if compound.iupac_name:
        upsert_name(
            connection=connection,
            molecule_id=molecule_id,
            name=compound.iupac_name,
            name_type="iupac_name",
        )
        inserted += 1

    synonyms = compound.synonyms

    if maximum_synonyms is not None:
        synonyms = synonyms[:maximum_synonyms]

    for synonym in synonyms:
        # Avoid inserting the IUPAC name again as a generic synonym.
        if (
            compound.iupac_name
            and synonym.casefold() == compound.iupac_name.casefold()
        ):
            continue

        upsert_name(
            connection=connection,
            molecule_id=molecule_id,
            name=synonym,
            name_type="synonym",
        )
        inserted += 1

    return inserted


def upsert_fingerprints(
    connection,
    molecule_id: int,
) -> None:
    """
    Generate fingerprints from the molecule stored in rdk.molecules.

    If featmorganbv_fp is not available in your RDKit cartridge, replace it
    with the fingerprint function selected by your database colleagues.
    """

    query = """
        INSERT INTO rdk.fingerprints (
            molecule_id,
            mfp2,
            ffp2
        )
        SELECT
            molecule_id,
            morganbv_fp(m),
            featmorganbv_fp(m)
        FROM rdk.molecules
        WHERE molecule_id = %s
        ON CONFLICT (molecule_id)
        DO UPDATE SET
            mfp2 = EXCLUDED.mfp2,
            ffp2 = EXCLUDED.ffp2
    """

    with connection.cursor() as cursor:
        cursor.execute(query, (molecule_id,))

        if cursor.rowcount != 1:
            raise RuntimeError(
                f"Could not generate fingerprints for molecule_id={molecule_id}"
            )


def record_failure(
    failure_file,
    source_id: Any,
    inchi_key: Any,
    reason: str,
) -> None:
    safe_reason = reason.replace("\t", " ").replace("\n", " ")
    failure_file.write(
        f"{source_id}\t{inchi_key or ''}\t{safe_reason}\n"
    )
    failure_file.flush()


def process_molecules(
    connection,
    rows: List[Dict[str, Any]],
    dry_run: bool,
    refresh_existing: bool,
    maximum_synonyms: Optional[int],
    failure_log_path: str,
) -> None:
    client = PubChemClient()

    success_count = 0
    skipped_count = 0
    failure_count = 0

    with open(failure_log_path, "a", encoding="utf-8") as failure_file:
        if failure_file.tell() == 0:
            failure_file.write("source_id\tinchi_key\treason\n")

        total = len(rows)

        for index, row in enumerate(rows, start=1):
            source_id = row["source_id"]
            inchi_key = normalize_inchi_key(row["inchi_key"])

            if not inchi_key:
                failure_count += 1
                logging.error(
                    "[%s/%s] Invalid InChIKey for source ID %s: %r",
                    index,
                    total,
                    source_id,
                    row["inchi_key"],
                )
                record_failure(
                    failure_file,
                    source_id,
                    row["inchi_key"],
                    "Invalid InChIKey format",
                )
                continue

            try:
                if (
                    not refresh_existing
                    and molecule_already_complete(connection, inchi_key)
                ):
                    skipped_count += 1
                    logging.info(
                        "[%s/%s] Already complete, skipping %s",
                        index,
                        total,
                        inchi_key,
                    )
                    continue

                logging.info(
                    "[%s/%s] Fetching %s",
                    index,
                    total,
                    inchi_key,
                )

                compound = client.fetch_compound(inchi_key)

                # Ensure PubChem resolved the expected full InChIKey.
                if compound.inchi_key.upper() != inchi_key.upper():
                    raise ValueError(
                        "PubChem returned a different InChIKey: "
                        f"{compound.inchi_key}"
                    )

                molecule_id = upsert_molecule(connection, compound)

                name_count = replace_pubchem_names(
                    connection=connection,
                    molecule_id=molecule_id,
                    compound=compound,
                    maximum_synonyms=maximum_synonyms,
                )

                upsert_fingerprints(connection, molecule_id)

                if dry_run:
                    connection.rollback()
                    logging.info(
                        "[%s/%s] DRY RUN successful: %s, CID %s, %s names",
                        index,
                        total,
                        inchi_key,
                        compound.cid,
                        name_count,
                    )
                else:
                    connection.commit()
                    logging.info(
                        "[%s/%s] Saved molecule_id=%s, CID=%s, names=%s",
                        index,
                        total,
                        molecule_id,
                        compound.cid,
                        name_count,
                    )

                success_count += 1

            except PubChemNotFound:
                connection.rollback()
                failure_count += 1

                logging.warning(
                    "[%s/%s] No PubChem compound found for %s",
                    index,
                    total,
                    inchi_key,
                )

                record_failure(
                    failure_file,
                    source_id,
                    inchi_key,
                    "No PubChem compound found",
                )

            except Exception as exc:
                connection.rollback()
                failure_count += 1

                logging.exception(
                    "[%s/%s] Failed for %s",
                    index,
                    total,
                    inchi_key,
                )

                record_failure(
                    failure_file,
                    source_id,
                    inchi_key,
                    str(exc),
                )

            finally:
                time.sleep(REQUEST_DELAY_SECONDS)

    logging.info(
        "Finished: success=%s, skipped=%s, failed=%s",
        success_count,
        skipped_count,
        failure_count,
    )


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Populate rdk.molecules, rdk.molecule_names and "
            "rdk.fingerprints using PubChem."
        )
    )

    parser.add_argument(
        "--dsn",
        required=True,
        help=(
            "PostgreSQL DSN, for example: "
            "'dbname=ckan_default user=ckan_default host=localhost'"
        ),
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Process only this many source rows.",
    )

    parser.add_argument(
        "--start-after-id",
        type=int,
        default=None,
        help="Process source rows whose public.molecules.id is greater than this.",
    )

    parser.add_argument(
        "--max-synonyms",
        type=int,
        default=100,
        help=(
            "Maximum PubChem synonyms stored per molecule. "
            "Use 0 to store no generic synonyms."
        ),
    )

    parser.add_argument(
        "--refresh-existing",
        action="store_true",
        help="Fetch and update molecules that already have fingerprints.",
    )

    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch and validate data but roll back every database change.",
    )

    parser.add_argument(
        "--failure-log",
        default="pubchem_failures.tsv",
        help="TSV file used to record missing or failed molecules.",
    )

    parser.add_argument(
        "--log-file",
        default="populate_rdk_from_pubchem.log",
        help="Migration log file.",
    )

    return parser.parse_args()


def configure_logging(log_file: str) -> None:
    formatter = logging.Formatter(
        "%(asctime)s %(levelname)s %(message)s"
    )

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)

    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setFormatter(formatter)

    root_logger.addHandler(console_handler)
    root_logger.addHandler(file_handler)


def main() -> int:
    args = parse_arguments()
    configure_logging(args.log_file)

    maximum_synonyms = args.max_synonyms

    if maximum_synonyms is not None and maximum_synonyms < 0:
        raise ValueError("--max-synonyms cannot be negative")

    connection = psycopg2.connect(args.dsn)
    connection.autocommit = False

    try:
        rows = load_source_inchi_keys(
            connection=connection,
            limit=args.limit,
            start_after_id=args.start_after_id,
        )

        connection.rollback()

        logging.info("Found %s source molecule rows.", len(rows))

        if not rows:
            logging.warning("No source InChIKeys were found.")
            return 0

        process_molecules(
            connection=connection,
            rows=rows,
            dry_run=args.dry_run,
            refresh_existing=args.refresh_existing,
            maximum_synonyms=maximum_synonyms,
            failure_log_path=args.failure_log,
        )

        return 0

    finally:
        connection.close()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        logging.error("Interrupted by user.")
        sys.exit(130)
    except Exception:
        logging.exception("Migration stopped because of a fatal error.")
        sys.exit(1)
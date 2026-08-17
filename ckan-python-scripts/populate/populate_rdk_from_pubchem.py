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
    molecular_formula: Optional[str]
    exact_mass: Optional[float]
    iupac_name: Optional[str]
    synonyms: List[str]


class PubChemNotFound(Exception):
    """Raised when PubChem has no compound for an InChIKey."""


class PubChemPermanentError(Exception):
    """Raised for a PubChem request that must not be retried."""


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
                # Space every PUG REST attempt, including requests made while
                # inspecting several candidate CIDs for one molecule.
                time.sleep(REQUEST_DELAY_SECONDS)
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

                # Other 4xx responses are permanent for this request and must
                # not consume the retry budget (notably HTTP 400).
                if 400 <= response.status_code < 500:
                    fault_code = None
                    fault_message = None
                    try:
                        fault = response.json().get("Fault", {})
                        fault_code = str(fault.get("Code") or "").strip()
                        fault_message = str(fault.get("Message") or "").strip()
                    except (AttributeError, TypeError, ValueError):
                        pass

                    detail = ": ".join(
                        value[:200]
                        for value in (fault_code, fault_message)
                        if value
                    )
                    message = f"PubChem HTTP {response.status_code}"
                    if detail:
                        message += f": {detail}"
                    try:
                        response.raise_for_status()
                    except requests.RequestException as exc:
                        raise PubChemPermanentError(message) from exc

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

            except PubChemPermanentError:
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

    def fetch_cids_by_inchi_key(self, inchi_key: str) -> List[str]:
        """Resolve all PubChem CIDs for an InChIKey in returned order."""
        encoded_key = quote(inchi_key, safe="")
        cids_url = (
            f"{PUBCHEM_BASE_URL}/compound/inchikey/{encoded_key}/cids/JSON"
        )
        data = self.get_json(cids_url)
        returned_cids = data.get("IdentifierList", {}).get("CID", [])

        cids: List[str] = []
        seen = set()
        for value in returned_cids:
            cid = str(value).strip()
            if not cid or cid in seen:
                continue
            seen.add(cid)
            cids.append(cid)

        if not cids:
            raise PubChemNotFound(inchi_key)

        return cids

    def fetch_properties_by_cid(self, cid: str) -> Dict[str, Any]:
        """Fetch non-SMILES properties for one authoritative PubChem CID."""
        encoded_cid = quote(cid, safe="")
        properties = "InChI,InChIKey,MolecularFormula,ExactMass,IUPACName"

        property_url = (
            f"{PUBCHEM_BASE_URL}/compound/cid/{encoded_cid}"
            f"/property/{properties}/JSON"
        )
        property_data = self.get_json(property_url)
        rows = (
            property_data
            .get("PropertyTable", {})
            .get("Properties", [])
        )

        if not rows:
            raise ValueError(f"PubChem returned no property row for CID {cid}")

        return rows[0]

    def fetch_compound(self, inchi_key: str) -> PubChemCompound:
        """Select the candidate CID with an exact complete InChIKey match."""
        requested_key = str(inchi_key).strip().upper()
        candidate_cids = self.fetch_cids_by_inchi_key(requested_key)

        matching_cid = None
        matching_row = None
        for cid in candidate_cids:
            row = self.fetch_properties_by_cid(cid)
            returned_key = str(row.get("InChIKey") or "").strip().upper()
            if returned_key == requested_key:
                matching_cid = cid
                matching_row = row
                break

        if matching_cid is None or matching_row is None:
            raise ValueError(
                "No PubChem CID returned an exact complete InChIKey match for "
                f"{requested_key}"
            )

        returned_key = matching_row.get("InChIKey")
        inchi = matching_row.get("InChI")

        if not inchi:
            raise ValueError(f"PubChem returned no InChI for CID {matching_cid}")

        if not returned_key:
            raise ValueError(f"PubChem returned no InChIKey for CID {matching_cid}")

        synonyms = self.fetch_synonyms(cid=matching_cid)

        exact_mass_value = matching_row.get("ExactMass")
        exact_mass = (
            float(exact_mass_value)
            if exact_mass_value not in (None, "")
            else None
        )

        return PubChemCompound(
            cid=matching_cid,
            inchi_key=str(returned_key),
            inchi=str(inchi),
            molecular_formula=matching_row.get("MolecularFormula"),
            exact_mass=exact_mass,
            iupac_name=matching_row.get("IUPACName"),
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
    refresh_existing: bool = False,
) -> List[Dict[str, Any]]:
    """Load resumable enrichment candidates from ``rdk.molecules``."""

    query = """
        SELECT
            molecule_id AS source_id,
            molecule_id,
            inchi_key,
            inchi_code,
            pubchem_cid
        FROM rdk.molecules
        WHERE inchi_key IS NOT NULL
          AND trim(inchi_key) <> ''
          AND (%(start_after_id)s IS NULL OR molecule_id > %(start_after_id)s)
          AND (%(refresh_existing)s OR pubchem_cid IS NULL OR trim(pubchem_cid) = '')
        ORDER BY molecule_id
    """

    parameters: Dict[str, Any] = {
        "start_after_id": start_after_id,
        "refresh_existing": refresh_existing,
    }

    if limit is not None:
        query += "\nLIMIT %(limit)s"
        parameters["limit"] = limit

    with connection.cursor(
        cursor_factory=psycopg2.extras.RealDictCursor
    ) as cursor:
        cursor.execute(query, parameters)
        return list(cursor.fetchall())


def update_pubchem_cid(
    connection,
    molecule_id: int,
    compound: PubChemCompound,
) -> None:
    """Update only the PubChem CID of one existing RDKit molecule."""

    query = """
        UPDATE rdk.molecules
        SET pubchem_cid = %(cid)s
        WHERE molecule_id = %(molecule_id)s
    """

    parameters = {
        "cid": compound.cid,
        "molecule_id": molecule_id,
    }

    with connection.cursor() as cursor:
        cursor.execute(query, parameters)
        if cursor.rowcount != 1:
            raise RuntimeError(
                f"Expected to update one row for molecule_id={molecule_id}, "
                f"updated {cursor.rowcount}"
            )


def upsert_name(
    connection,
    molecule_id: int,
    name: str,
    name_type: str,
    source: str = "PubChem",
) -> int:
    cleaned_name = name.strip()

    if not cleaned_name:
        return 0

    # Protect case variants because the database unique constraint is
    # intentionally case-sensitive.
    query = """
        INSERT INTO rdk.molecule_names (
            molecule_id,
            name,
            type,
            source
        )
        SELECT %s, %s, %s, %s
        WHERE NOT EXISTS (
            SELECT 1
            FROM rdk.molecule_names
            WHERE molecule_id = %s
              AND lower(name) = lower(%s)
        )
        ON CONFLICT DO NOTHING
    """

    with connection.cursor() as cursor:
        cursor.execute(
            query,
            (
                molecule_id,
                cleaned_name,
                name_type,
                source,
                molecule_id,
                cleaned_name,
            ),
        )
        return cursor.rowcount


def replace_pubchem_names(
    connection,
    molecule_id: int,
    compound: PubChemCompound,
    maximum_synonyms: Optional[int],
    refresh_existing: bool,
) -> int:
    """
    Replace only PubChem-sourced names.

    Names from CKAN, MassBank, Chemotion, or another source are preserved.
    """

    if refresh_existing:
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
        inserted += upsert_name(
            connection=connection,
            molecule_id=molecule_id,
            name=compound.iupac_name,
            name_type="iupac_name",
        )

    synonyms = compound.synonyms

    if maximum_synonyms is not None:
        synonyms = synonyms[:maximum_synonyms]

    seen = set()
    if compound.iupac_name and compound.iupac_name.strip():
        seen.add(compound.iupac_name.strip().casefold())

    for synonym in synonyms:
        cleaned_synonym = synonym.strip()
        normalized_synonym = cleaned_synonym.casefold()
        if not cleaned_synonym or normalized_synonym in seen:
            continue
        seen.add(normalized_synonym)
        # Avoid inserting the IUPAC name again as a generic synonym.
        if (
            compound.iupac_name
            and synonym.casefold() == compound.iupac_name.casefold()
        ):
            continue

        inserted += upsert_name(
            connection=connection,
            molecule_id=molecule_id,
            name=cleaned_synonym,
            name_type="synonym",
        )

    return inserted


def record_failure(
    failure_file,
    molecule_id: Any,
    inchi_key: Any,
    reason: str,
) -> None:
    safe_reason = reason.replace("\t", " ").replace("\n", " ")
    failure_file.write(
        f"{molecule_id}\t{inchi_key or ''}\t{safe_reason}\n"
    )
    failure_file.flush()


def process_molecules(
    connection,
    rows: List[Dict[str, Any]],
    dry_run: bool,
    refresh_existing: bool,
    maximum_synonyms: Optional[int],
    failure_log_path: str,
) -> Dict[str, int]:
    """Enrich each molecule in its own transaction and continue on failure."""
    client = PubChemClient()

    success_count = 0
    skipped_count = 0
    failure_count = 0
    inserted_name_count = 0

    with open(failure_log_path, "a", encoding="utf-8") as failure_file:
        if failure_file.tell() == 0:
            failure_file.write("molecule_id\tinchi_key\treason\n")

        total = len(rows)

        for index, row in enumerate(rows, start=1):
            source_id = row["source_id"]
            molecule_id = row["molecule_id"]
            inchi_key = normalize_inchi_key(row["inchi_key"])

            if not inchi_key:
                connection.rollback()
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
                if not refresh_existing and str(row.get("pubchem_cid") or "").strip():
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

                returned_inchi_key = normalize_inchi_key(compound.inchi_key)
                if not compound.cid or not str(compound.cid).strip():
                    raise ValueError("PubChem returned no CID")
                if not compound.inchi or not str(compound.inchi).strip():
                    raise ValueError("PubChem returned no InChI")
                if not returned_inchi_key:
                    raise ValueError("PubChem returned no valid InChIKey")

                # Compare the complete normalized InChIKey, including both
                # suffix blocks; connectivity-only matches are insufficient.
                if returned_inchi_key != inchi_key:
                    raise ValueError(
                        "PubChem returned a different InChIKey: "
                        f"{compound.inchi_key}"
                    )

                update_pubchem_cid(connection, molecule_id, compound)

                name_count = replace_pubchem_names(
                    connection=connection,
                    molecule_id=molecule_id,
                    compound=compound,
                    maximum_synonyms=maximum_synonyms,
                    refresh_existing=refresh_existing,
                )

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
                inserted_name_count += name_count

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
        "Finished: total selected=%s, succeeded=%s, skipped=%s, failed=%s, "
        "PubChem name rows inserted=%s",
        len(rows),
        success_count,
        skipped_count,
        failure_count,
        inserted_name_count,
    )
    return {
        "total_selected": len(rows),
        "succeeded": success_count,
        "skipped": skipped_count,
        "failed": failure_count,
        "pubchem_names_inserted": inserted_name_count,
    }


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Enrich existing rdk.molecules with PubChem CID and names only. "
            "This script does not insert molecules or modify structures or "
            "fingerprints."
        )
    )

    parser.add_argument(
        "--dsn",
        default=None,
        help=(
            "Optional PostgreSQL DSN. If omitted, libpq reads PGHOST, PGPORT, "
            "PGDATABASE, PGUSER and PGPASSWORD from the environment."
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
        help="Process rdk.molecules rows whose molecule_id is greater than this.",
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
        help=(
            "Also refetch rows with an existing PubChem CID, refreshing only "
            "the CID and PubChem-sourced names."
        ),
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

    connection = psycopg2.connect(args.dsn if args.dsn is not None else "")
    connection.autocommit = False

    try:
        rows = load_source_inchi_keys(
            connection=connection,
            limit=args.limit,
            start_after_id=args.start_after_id,
            refresh_existing=args.refresh_existing,
        )

        connection.rollback()

        logging.info("Found %s source molecule rows.", len(rows))

        if not rows:
            logging.info(
                "Finished: total selected=0, succeeded=0, skipped=0, failed=0, "
                "PubChem name rows inserted=0"
            )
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

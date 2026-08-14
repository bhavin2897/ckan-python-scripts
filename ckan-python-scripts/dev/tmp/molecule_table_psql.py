#!/usr/bin/env python3

import os
import base64
import psycopg2
from rdkit import Chem
from rdkit.Chem import rdFingerprintGenerator
from rdkit.DataStructs import BitVectToBinaryText


DB_CONFIG = {
    "host": os.getenv("PGHOST", "localhost"),
    "port": os.getenv("PGPORT", "5432"),
    "dbname": os.getenv("PGDATABASE", "ckan_default"),
    "user": os.getenv("PGUSER", "ckan_default"),
    "password": os.getenv("PGPASSWORD", "123456789"),
}

LIMIT = 100

def classify_failure(smiles, inchi, inchikey):
    if not smiles and not inchi:
        if inchikey and "Short-RInChIKey" in str(inchikey):
            return "short_rinchikey_only"
        return "no_structure_input"

    if smiles and not inchi:
        return "invalid_smiles"

    if inchi and not smiles:
        return "invalid_inchi"

    return "invalid_smiles_and_inchi"

def mol_from_smiles(smiles):
    if not smiles:
        return None
    return Chem.MolFromSmiles(smiles)


def mol_from_inchi(inchi):
    if not inchi:
        return None
    return Chem.MolFromInchi(inchi)


def fingerprint_to_base64(fp):
    binary = BitVectToBinaryText(fp)
    return base64.b64encode(binary).decode("utf-8")


def normalize_molecule(smiles, inchi):
    mol = None
    input_source = None

    # Prefer SMILES
    mol = mol_from_smiles(smiles)
    if mol is not None:
        input_source = "SMILES"
    else:
        # Fallback to InChI
        mol = mol_from_inchi(inchi)
        if mol is not None:
            input_source = "InChI"

    if mol is None:
        return {
            "status": "failed",
            "input_source": None,
            "smiles_canon": None,
            "fp_b64": None,
            "fp_popcnt": None,
        }

    smiles_canon = Chem.MolToSmiles(mol, canonical=True)

    fp_generator = rdFingerprintGenerator.GetMorganGenerator(
        radius=2,
        fpSize=2048
    )

    fp = fp_generator.GetFingerprint(mol)

    return {
        "status": "ok",
        "input_source": input_source,
        "smiles_canon": smiles_canon,
        "fp_b64": fingerprint_to_base64(fp),
        "fp_popcnt": fp.GetNumOnBits(),
    }


def main():
    conn = psycopg2.connect(**DB_CONFIG)

    query = """
        SELECT
            id,
            inchi_key,
            smiles,
            inchi
        FROM molecules
        LIMIT %s;
    """

    total = 0
    ok = 0
    failed = 0
    smiles_used = 0
    inchi_used = 0

    with conn.cursor() as cur:
        cur.execute(query, (LIMIT,))
        rows = cur.fetchall()

        print("id,inchikey,input_source,smiles_canon,fp_popcnt,status")

        for row in rows:
            molecule_id, inchikey, smiles, inchi = row
            result = normalize_molecule(smiles, inchi)

            total += 1

            if result["status"] == "ok":
                ok += 1
                if result["input_source"] == "SMILES":
                    smiles_used += 1
                elif result["input_source"] == "InChI":
                    inchi_used += 1
            elif result["status"] == "failed":
                print("\nFAILED MOLECULE")
                print(f"id:       {molecule_id}")
                print(f"inchikey: {inchikey}")
                print(f"smiles:   {smiles}")
                print(f"inchi:    {inchi}")
                failed += 1

            print(
                f"{molecule_id},"
                f"{inchikey},"
                f"{result['input_source']},"
                f"{result['smiles_canon']},"
                f"{result['fp_popcnt']},"
                f"{result['status']}"
            )

    conn.close()

    print("\nSummary")
    print("-------")
    print(f"Total molecules checked: {total}")
    print(f"Parsed successfully:     {ok}")
    print(f"Failed:                  {failed}")
    print(f"Used SMILES:             {smiles_used}")
    print(f"Used InChI fallback:     {inchi_used}")


if __name__ == "__main__":
    main()

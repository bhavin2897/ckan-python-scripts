import random
from ckanapi import RemoteCKAN
import requests
import xml.etree.ElementTree as ET

from numpy.lib.shape_base import row_stack

# Configuration
CKAN_TEST_URL = "http://ckanchem11.test.service.tib.eu"
CKAN_PROD_SERVER ="https://search.nfdi4chem.de"
CKAN_LOCAL_PATH = "http://localhost:5000/"

API_KEY_LOCAL = "eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJqdGkiOiJKUGZYMjRyNTZUOHZuUURFZEFtay1nZmd4dnl3NjRaNG9Qb1dPNVRSS1ZfeUt3RmtXSUFyQ0tDYWdIVWwtdUpHX2MxMUI4NXZlb2s5dWFFZSIsImlhdCI6MTczMTY1ODEyOX0.ANX-F5CBmoTf2V4_7nhoki3W__MT1F3rIjdhV3i0ZqQ"
API_KEY_TEST_SERVER = "eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJqdGkiOiJLN0FsbTc1QldjR0Y2TDdpa2Mxai1HaW5lVTN0Y0JvaFEwcld2bnhJem1mdmxoWVZtZ1JpSmtvanFJa1FYcnM1cmRsbURNTTNQbTAySTljSiIsImlhdCI6MTczOTM2NTYxMn0.HV1zhr2-0SWAP36wMrShKUZGYB3J1t3Q3ghTciTilhs"
API_KEY_PROD_SERVER = "eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJqdGkiOiJhbmwySWNqZmlzb2FfZGp2VUowYnlYdzQ2TFd3dzlNcnBrRVZrLWY2ZURpa19OSHFGWlJTQUY1UFhFSVExdzIya21uNkkwUkRWcEc4QzJQXyIsImlhdCI6MTc1MDIzNjA4Mn0.geND46a9u06ScmpisBtEHhSi9cvoQV3jxAA0bj9OsNQ"

OWNER_ORG_TEST_MASSBANK = "6f618079-ab32-43dc-b998-c2dfa28f4b90"
OWNER_ORG_TEST_MASSBANK_2="db70da0b-ef22-4ee7-b8e1-ef4f4c0aaea5"
OWNER_ORG_TEST_MASSBANK_UPLOAD= "79044973-7aa6-4627-b852-29bea3feabd8"
OWNER_ORG_LOCAL_MASSBANK = "d0811eab-6380-4fea-89c9-c123dd9b08d9"

OWNER_ORG_PROD_MASSBANK = "156e8074-ae7b-4094-83cb-afb3529824c4"



# CHEMOTION_URL = "https://www.chemotion-repository.net/api/v1/public/metadata/download_json?type=Container&id=0&inchikey={inchi_key}"
PUBCHEM_URL = "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/inchiKey/{inchi_key}/property/IUPACName/json"
PUBCHEM_SYNONYMS_URL = "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/inchikey/{inchi_key}/synonyms/XML"


FIELD_MAPPING = {
    "exactmass": "exactmass",
    "inchi": "inchi",
    "inchi_key": "inchi_key",
    "smiles": "smiles",
    "iupacName": "iupacName",
    "mol_formula": "mol_formula",
}


# Utility Functions
def generate_unique_molecule_id(ckan):
    """Generate a unique molecule ID."""
    while True:
        molecule_id = f"nfdi4chem-mol{random.randint(1000, 99999)}"
        try:
            ckan.action.package_show(id=molecule_id)
        except Exception:
            return molecule_id


def fetch_data_from_url(url):
    """Fetch data from a URL and return JSON or XML response."""
    try:
        response = requests.get(url)
        if response.status_code == 200:
            return response.content
        print(f"Request to {url} returned status {response.status_code}")
    except Exception as e:
        print(f"Error fetching data from {url}: {e}")
    return None


# def get_name_from_chemotion(inchi_key):
#     """Fetch name and IUPAC name from Chemotion."""
#     url = CHEMOTION_URL.format(inchi_key=inchi_key)
#     data = fetch_data_from_url(url)
#     if data:
#         try:
#             json_data = requests.get(url).json()
#             about = json_data.get("about")
#             if about and len(about) > 0:
#                 part = about[0].get("hasBioChemEntityPart", {})
#                 return part.get("name"), part.get("iupacName")
#         except Exception as e:
#             print(f"Error parsing Chemotion response: {e}")
#     return None, None


def get_iupac_name_from_pubchem(inchi_key):
    """Fetch IUPAC name from PubChem."""
    url = PUBCHEM_URL.format(inchi_key=inchi_key)
    data = fetch_data_from_url(url)
    if data:
        try:
            json_data = requests.get(url).json()
            return json_data["PropertyTable"]["Properties"][0]["IUPACName"]
        except Exception as e:
            print(f"Error parsing PubChem response: {e}")
    return None


def get_synonyms_from_pubchem(inchi_key):
    """Fetch synonyms (alternate names) from PubChem."""
    url = PUBCHEM_SYNONYMS_URL.format(inchi_key=inchi_key)
    data = fetch_data_from_url(url)
    if data:
        try:
            root = ET.fromstring(data)
            print([synonym.text for synonym in root.findall(".//Synonym")])
            return [synonym.text for synonym in root.findall(".//Synonym")]

        except Exception as e:
            print(f"Error parsing PubChem synonyms: {e}")
    return []


# CKAN Functions
def find_molecule_by_inchi_key(ckan, inchi_key):
    """Check if a molecule exists in CKAN by InChI key."""
    try:
        results = ckan.action.package_search(q=f"inchi_key:{inchi_key} AND type:molecule", rows=1)
        if results["count"] > 0:
            return results["results"][0]
    except Exception as e:
        print(f"Error searching for molecule: {e}")
    return None


def create_molecule(ckan, dataset, molecule_id):
    """Create a new molecule package in CKAN."""
    inchi_key = dataset.get("inchi_key")
    iupac_name = dataset.get("iupacName") or get_iupac_name_from_pubchem(inchi_key)
    alternate_name = get_synonyms_from_pubchem(inchi_key)

    metadata = {
        "type": "molecule",
        "name": molecule_id,
        "title": iupac_name or f"{molecule_id}(Unknown Molecule)",
        "alternate_name": alternate_name,
        **{molecule_field: dataset.get(dataset_field) for dataset_field, molecule_field in FIELD_MAPPING.items() if dataset.get(dataset_field)}
    }

    try:
        return ckan.action.package_create(**metadata)
    except Exception as e:
        print(f"Failed to create molecule: {e}")
    return None


def update_molecule(ckan, molecule_id, metadata_updates):
    """Update an existing molecule package in CKAN."""
    try:
        existing_molecule = ckan.action.package_show(id=molecule_id)
        updated_metadata = {**existing_molecule, **metadata_updates, "id": molecule_id}
        return ckan.action.package_update(**updated_metadata)
    except Exception as e:
        print(f"Failed to update molecule: {e}")
    return None


def create_relationship(ckan, subject_id, object_id, relation_type="related_to"):
    """
    Create a relationship between two entities using relationship_relation_create.
    """
    try:
        relationship_data = {
            "subject_id": subject_id,
            "object_id": object_id,
            "relation_type": relation_type
        }
        ckan.action.relationship_relation_create(**relationship_data)
        print(f"Successfully created relationship: {subject_id} -> {object_id}")
    except Exception as e:
        print(f"Failed to create relationship: {str(e)}")


def ensure_dataset_has_molecule(ckan, dataset):
    """Ensure the dataset has an associated molecule."""
    inchi_key = dataset.get("inchi_key")
    if not inchi_key:
        print(f"Dataset {dataset['id']} missing InChI key.")
        return None

    # Check for existing molecule
    molecule = find_molecule_by_inchi_key(ckan, inchi_key)
    if molecule:
        print(f"Molecule {molecule['id']} exists for dataset {dataset['id']}.")
        create_relationship(ckan, dataset["id"], molecule["id"])
        reindex_package(ckan, molecule["id"])  # reindex existing
        return molecule["id"]

    # Create new molecule
    molecule_id = generate_unique_molecule_id(ckan)
    created_molecule = create_molecule(ckan, dataset, molecule_id)
    if created_molecule:
        create_relationship(ckan, dataset["id"], created_molecule["id"])
        reindex_package(ckan, created_molecule["id"])  # reindex new
        return created_molecule["id"]
    return None

def dataset_has_molecule_relationship(ckan, dataset_id):
    """
    Check if dataset already has a relationship to any molecule package.
    """

    try:
        relationships = ckan.action.package_relationships_list(id=dataset_id)
    except Exception as e:
        print(f"Could not read relationships for dataset {dataset_id}: {e}")
        return False

    for rel in relationships:
        subject_id = rel.get("subject")
        object_id = rel.get("object")

        other_id = object_id if subject_id == dataset_id else subject_id

        if not other_id:
            continue

        try:
            other_pkg = ckan.action.package_show(id=other_id)

            if other_pkg.get("type") == "molecule":
                return True

        except Exception as e:
            print(f"Could not check related package {other_id}: {e}")

    return False


def process_latest_missing_datasets(ckan):
    """
    Process only latest active datasets modified in 2026,
    and only those missing molecule relationships.
    """

    rows = 1000
    start = 0

    total_checked = 0
    total_skipped_existing_molecule = 0
    total_skipped_missing_inchi = 0
    total_created_or_linked = 0

    while True:
        result = ckan.action.package_search(
            q=f"owner_org:{OWNER_ORG_PROD_MASSBANK} AND type:dataset",
            fq=(
                "state:active "
                "metadata_modified:[2026-01-01T00:00:00Z TO 2027-01-01T00:00:00Z}"
            ),
            rows=rows,
            start=start,
            sort="metadata_modified asc"
        )

        datasets = result.get("results", [])
        total_found = result.get("count", 0)

        if not datasets:
            break

        print(f"\nProcessing batch {start + 1} to {start + len(datasets)} of {total_found}")

        for dataset in datasets:
            dataset_id = dataset["id"]
            dataset_name = dataset.get("name")

            total_checked += 1

            print(f"\nChecking dataset: {dataset_name} | {dataset_id}")

            if dataset_has_molecule_relationship(ckan, dataset_id):
                print(f"Skipping: already has molecule relationship.")
                total_skipped_existing_molecule += 1
                continue

            if not dataset.get("inchi_key"):
                print(f"Skipping: missing InChI key.")
                total_skipped_missing_inchi += 1
                continue

            molecule_id = ensure_dataset_has_molecule(ckan, dataset)

            if molecule_id:
                print(f"Created/linked molecule: {molecule_id}")
                total_created_or_linked += 1
            else:
                print(f"Failed to create/link molecule for dataset {dataset_id}")

        start += rows

    print("\nFinished.")
    print(f"Datasets checked: {total_checked}")
    print(f"Created or linked molecules: {total_created_or_linked}")
    print(f"Skipped, already had molecule: {total_skipped_existing_molecule}")
    print(f"Skipped, missing InChI key: {total_skipped_missing_inchi}")

def reindex_package(ckan, package_id):
    """Trigger Solr reindex for a single package."""
    try:
        ckan.action.package_patch(id=package_id)
        print(f"Reindexed: {package_id}")
    except Exception as e:
        print(f"Reindexing failed for {package_id}: {e}")



# Main Execution
if __name__ == "__main__":
    ckan_client = RemoteCKAN(CKAN_PROD_SERVER, apikey=API_KEY_PROD_SERVER)
    process_latest_missing_datasets(ckan_client)

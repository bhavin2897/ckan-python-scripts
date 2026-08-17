import os
import time
import requests
import psycopg2
from concurrent.futures import ThreadPoolExecutor, as_completed
import datetime

owner_org = '39a169ed-deac-4d61-99b3-db578605807a'

# Function to connect to PostgreSQL database
def connect_db():
    conn = psycopg2.connect(
        host="127.0.0.1",
        port="5432",
        database="ckan_default",
        user="ckan_default",
        password=os.environ["PGPASSWORD"]
    )
    return conn

# Function to get all package IDs starting with 'nmrxiv-' for a given owner_org
def get_package_ids(owner_org):
    print(f"Owner org: {owner_org}")  # Debugging line to check the owner_org
    conn = connect_db()
    cursor = conn.cursor()

    query = "SELECT id FROM package WHERE owner_org = '39a169ed-deac-4d61-99b3-db578605807a' AND id LIKE 'nmrxiv-%'"
    cursor.execute(query)
    package_ids = cursor.fetchall()

    cursor.close()
    conn.close()

    return [pkg[0] for pkg in package_ids]


# Function to get all molecule IDs for a given package ID
def get_molecule_ids(package_id):
    conn = connect_db()
    cursor = conn.cursor()

    query = "SELECT molecules_id FROM molecule_rel_data WHERE package_id = %s"
    cursor.execute(query, (package_id,))
    molecule_ids = cursor.fetchall()

    cursor.close()
    conn.close()

    return [molecule[0] for molecule in molecule_ids]

# Function to get the InChI key for a given molecule ID
def get_inchi_key(molecule_id):
    conn = connect_db()
    cursor = conn.cursor()

    query = "SELECT inchi_key FROM molecules WHERE id = %s"
    cursor.execute(query, (molecule_id,))
    inchi_key = cursor.fetchone()

    cursor.close()
    conn.close()

    if inchi_key:
        return inchi_key[0]
    else:
        return None

# Function to fetch IUPAC name using the nmrxiv API
def get_iupac_name(nmrxiv_id, max_retries=2, backoff_factor=1):
    nmrxiv_url = f"https://nmrxiv.org/api/v1/schemas/bioschemas/{nmrxiv_id}"

    retries = 0
    while retries < max_retries:
        try:
            # Fetch IUPAC name with timeout
            response = requests.get(nmrxiv_url, timeout=10)
            response.raise_for_status()  # Check if response is successful

            # Parse JSON response to get the IUPAC name
            data = response.json()
            is_part_of = data.get("isPartOf", {})
            about = is_part_of.get("about", {})
            has_bio_chem_entity_part = about.get("hasBioChemEntityPart", [])

            # Check if 'hasBioChemEntityPart' is a list and process it accordingly
            if isinstance(has_bio_chem_entity_part, list) and len(has_bio_chem_entity_part) > 0:
                # Assuming you want to get the 'iupacName' from the first item in the list
                iupac_name = has_bio_chem_entity_part[0].get("iupacName", None)
            else:
                iupac_name = None  # Extracting 'iupac_name' field

            if iupac_name:
                return iupac_name
            else:
                print(f"No IUPAC name found for ID {nmrxiv_id}")
                return None

        except requests.exceptions.RequestException as e:
            retries += 1
            wait_time = backoff_factor * (2 ** retries)  # Exponential backoff
            print(f"Connection error for {nmrxiv_id}: {e}. Retrying in {wait_time} seconds...")
            time.sleep(wait_time)
        except (KeyError, IndexError, ValueError) as e:
            print(f"Error parsing response for ID {nmrxiv_id}: {e}")
            return None

    # If all retries fail, return None
    print(f"Failed to retrieve data for ID: {nmrxiv_id} after {max_retries} retries.")
    return None

# Function to update the IUPAC name in the molecules table
def update_iupac_name(molecule_id, iupac_name):
    conn = connect_db()
    cursor = conn.cursor()

    query = """
        UPDATE molecules
        SET iupac_name = %s
        WHERE id = %s
    """
    cursor.execute(query, (iupac_name, molecule_id))

    conn.commit()
    cursor.close()
    conn.close()

# Main function to process all packages for an owner organization
def process_all_packages(owner_org):
    # Get all package IDs starting with 'nmrxiv-' for the given owner_org
    package_ids = get_package_ids(owner_org)

    # Process each package
    for package_id in package_ids:
        nmrxiv_id = package_id.split('-')[-1]  # Extract 'd1234' part from 'nmrxiv-d1234'

        # Get all molecule IDs for the package
        molecule_ids = get_molecule_ids(package_id)

        # Process each molecule
        for molecule_id in molecule_ids:
            # Get the InChI key for the molecule
            inchi_key = get_inchi_key(molecule_id)

            if inchi_key:
                # Fetch IUPAC name using the nmrxiv API
                iupac_name = get_iupac_name(nmrxiv_id)

                if iupac_name:
                    # Update the IUPAC name in the database
                    update_iupac_name(molecule_id, iupac_name)
                    print(f"Updated molecule {molecule_id} with IUPAC name: {iupac_name}")
                else:
                    print(f"No IUPAC name found for InChIKey {inchi_key}")
            else:
                print(f"No InChI key found for molecule {molecule_id}")

# Run the process for all packages in the given owner organization
if __name__ == "__main__":
    owner_org = '0170ebc4-b55a-47a9-96b2-9981cef2ac7e'  # Replace with the actual owner_org

    # Log the start time
    start = datetime.datetime.now()
    print(f"Process started at: {start}")

    # Process all packages for the owner organization
    process_all_packages(owner_org)

    # Log the stop time
    stop = datetime.datetime.now()
    print(f"Process finished at: {stop}")

    # Calculate and print total time taken
    total_time = stop - start
    print(f"Total time taken: {total_time}")

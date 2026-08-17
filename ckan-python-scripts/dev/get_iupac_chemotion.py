import os
import time
import requests
import psycopg2
from concurrent.futures import ThreadPoolExecutor, as_completed
import datetime

# Function to fetch IUPAC name using Chemotion API
def get_iupac_name_from_chemotion(inchi_key, max_retries=2, backoff_factor=1):
    chemotion_url = f"https://www.chemotion-repository.net/api/v1/public/metadata/download_json?type=Container&id=0&inchikey={inchi_key}"

    retries = 0
    while retries < max_retries:
        try:
            # Fetch IUPAC name with timeout
            response = requests.get(chemotion_url, timeout=10)
            response.raise_for_status()  # Check if response is successful

            # Parse JSON response to get the IUPAC name
            data = response.json()
            about = data.get("about", [])
            has_bio_chem_entity_part = about[0].get("hasBioChemEntityPart", {})
            iupac_name = has_bio_chem_entity_part.get("iupacName", None) # Extracting 'iupac_name' field from Chemotion's response
            molecule_name = has_bio_chem_entity_part.get("name", None)

            return iupac_name, molecule_name


        except requests.exceptions.RequestException as e:

            retries += 1

            wait_time = backoff_factor * (2 ** retries)  # Exponential backoff

            print(f"Connection error for {inchi_key}: {e}. Retrying in {wait_time} seconds...")

            time.sleep(wait_time)

        except (KeyError, IndexError, ValueError) as e:

            print(f"Error parsing response for InChIKey {inchi_key}: {e}")

            return None, None

    # If all retries fail, return None
    print(f"Failed to retrieve data for InChIKey: {inchi_key} after {max_retries} retries.")
    return None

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

# Function to update the database with IUPAC name
def update_db(conn, inchi_key, iupac_name, molecule_name):
    cursor = conn.cursor()

    # Prepare SQL query to update the database
    query = """
        UPDATE molecules
        SET iupac_name = %s, molecule_name = %s
        WHERE inchi_key = %s
    """
    # Execute the query
    cursor.execute(query, (iupac_name, molecule_name,inchi_key))

    # Commit the transaction to save changes
    conn.commit()
    cursor.close()

# Function to fetch all InChIKeys from the database
def get_all_inchi_keys():
    conn = connect_db()
    cursor = conn.cursor()

    # Fetch all InChIKeys where iupac_name is not yet populated
    cursor.execute("SELECT DISTINCT inchi_key FROM molecules WHERE molecule_name IS NULL")
    inchi_keys = cursor.fetchall()  # Fetch all results as a list of tuples

    # Close cursor and connection
    cursor.close()
    conn.close()

    return [key[0] for key in inchi_keys]  # Return a list of InChIKeys

# Function to process a single InChIKey
def process_inchi_key(inchi_key):
    # Each thread gets its own database connection
    conn = connect_db()
    try:
        # Fetch IUPAC name from Chemotion
        iupac_name, molecule_name = get_iupac_name_from_chemotion(inchi_key)

        # If name is found, update the database
        if iupac_name or molecule_name:
            update_db(conn, inchi_key, iupac_name, molecule_name)
            print(f"Updated {inchi_key} with IUPAC name: {iupac_name} and Molecule name: {molecule_name}")
        else:
            print(f"No IUPAC or Molecule name found for InChIKey: {inchi_key}")
    except Exception as e:
        print(f"Error processing InChIKey {inchi_key}: {e}")
    finally:
        conn.close()

# Main function to process all InChIKeys using parallel processing
def process_all_inchi_keys():
    # Fetch all InChIKeys from the database
    inchi_keys = get_all_inchi_keys()

    # Use ThreadPoolExecutor to process InChIKeys in parallel
    with ThreadPoolExecutor(max_workers=20) as executor:
        # Create a list of futures
        futures = [executor.submit(process_inchi_key, inchi_key) for inchi_key in inchi_keys]

        # Process results as they complete
        for future in as_completed(futures):
            try:
                future.result()  # This will raise any exceptions from the thread, if any
            except Exception as e:
                print(f"An error occurred: {e}")

# Run the process for all InChIKeys in parallel
if __name__ == "__main__":
    # Log the start time
    start = datetime.datetime.now()
    print(f"Process started at: {start}")

    # Run the InChIKey processing
    process_all_inchi_keys()

    # Log the stop time
    stop = datetime.datetime.now()
    print(f"Process finished at: {stop}")

    # Calculate and print total time taken
    total_time = stop - start
    print(f"Total time taken: {total_time}")

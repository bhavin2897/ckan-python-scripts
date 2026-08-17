import os
import json
import psycopg2

# Load the JSON data
with open('MassBank_all_files.json', 'r') as file:
    json_data = json.load(file)
print("JSON data loaded")
# Database connection details
conn = psycopg2.connect(
        host="127.0.0.1",
        port="5432",
        database="ckan_default",
        user="ckan_default",
        password=os.environ["PGPASSWORD"]
    )

# Connect to PostgreSQL
#conn = psycopg2.connect(**db_params)
cur = conn.cursor()
print("Connecting to PostgreSQL")
# Iterate through the JSON data and update each entry

for entry in json_data:
    inchi_key = entry.get('inChIKey')
    alternate_names = entry.get('alternateName')

    if not inchi_key or not alternate_names:
        print(f"Skipping entry due to missing InChIKey or alternateName: {entry}")
        continue

    # Convert alternate_names to a comma-separated string if it's a list
    if isinstance(alternate_names, list):
        alternate_names_str = ', '.join(alternate_names)
    else:
        alternate_names_str = alternate_names

    try:
        # Update statement
        cur.execute(
            """
            UPDATE molecules
            SET alternate_names = %s
            WHERE inchi_key = %s
            """,
            (alternate_names_str, inchi_key)
        )

        # Print debug information
        if cur.rowcount > 0:
            print(f"Updated {cur.rowcount} row(s) for InChIKey: {inchi_key}")
        else:
            print(f"No rows matched for InChIKey: {inchi_key}")

    except Exception as e:
        print(f"Error updating record for InChIKey {inchi_key}: {e}")

# Commit and close the connection
conn.commit()
cur.close()
conn.close()



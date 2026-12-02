"""
NFDI4Chem RDF Catalog Downloader for QLever

Downloads dataset metadata from the NFDI4Chem Search Service
using the ChemDCAT-AP RDF profile.

The script:
- Retrieves the CKAN catalog using Hydra-based pagination.
- Parses and saves each catalog page as a Turtle (.ttl) file.
- Reports the number of downloaded datasets and RDF triples.
- Prepares RDF files for indexing and SPARQL querying in QLever.

Dependencies:
    pip install requests rdflib

Usage:
    python download_catalog_ttl.py

Output:
    RDF.nfdi4chem/catalog_XXXXX.ttl

QLever workflow:
    qlever get-data
    qlever index
    qlever start

Note:
    The dataset count is cumulative, not globally deduplicated.
    Complete catalog retrieval depends on CKAN's pagination metadata.
"""

## Requirment pip install requests rdflib

import requests
import time

from pathlib import Path
from rdflib import Graph, Namespace

URL = "https://search.nfdi4chem.de/catalog.ttl"
PROFILE = "chem_dcat_ap"

HYDRA = Namespace("http://www.w3.org/ns/hydra/core#")

output = Path("RDF.nfdi4chem")
output.mkdir(exist_ok=True)

page = 1

while True:

    response = requests.get(
        URL,
        params={
            "profiles": PROFILE,
            "page": page
        },
        timeout=120
    )

    response.raise_for_status()

    graph = Graph()
    graph.parse(
        data=response.text,
        format="turtle",
        publicID=response.url
    )

    filename = output / f"catalog_{page:05d}.ttl"
    graph.serialize(destination=str(filename), format="turtle")

    print(f"Downloaded page {page}: {len(graph)} triples")

    next_page = (
        next(graph.objects(None, HYDRA.next), None)
        or next(graph.objects(None, HYDRA.nextPage), None)
    )

    if not next_page:
        break

    page += 1
    time.sleep(1)
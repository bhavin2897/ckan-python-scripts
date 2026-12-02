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
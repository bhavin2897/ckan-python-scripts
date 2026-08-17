import importlib.util
import pathlib
import sys
import tempfile
import types
import unittest
from unittest import mock

import requests


SCRIPT_PATH = pathlib.Path(__file__).with_name("populate_rdk_from_pubchem.py")
if "psycopg2" not in sys.modules:
    psycopg2_stub = types.ModuleType("psycopg2")
    extras_stub = types.ModuleType("psycopg2.extras")
    extras_stub.RealDictCursor = object
    psycopg2_stub.extras = extras_stub
    sys.modules["psycopg2"] = psycopg2_stub
    sys.modules["psycopg2.extras"] = extras_stub
SPEC = importlib.util.spec_from_file_location("populate_rdk_from_pubchem", SCRIPT_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)

VALID_KEY = "AAAAAAAAAAAAAA-BBBBBBBBBB-C"
OTHER_KEY = "AAAAAAAAAAAAAA-BBBBBBBBBB-D"


class FakeCursor:
    def __init__(self, connection):
        self.connection = connection
        self.rowcount = 0

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query, parameters=None):
        normalized = " ".join(query.split())
        self.connection.statements.append((normalized, parameters))
        if normalized.startswith("UPDATE rdk.molecules"):
            self.rowcount = self.connection.update_rowcount
        elif normalized.startswith("INSERT INTO rdk.molecule_names"):
            name = parameters[1]
            key = name.casefold()
            if key in self.connection.existing_names:
                self.rowcount = 0
            else:
                self.connection.existing_names.add(key)
                self.rowcount = 1
        else:
            self.rowcount = 1

    def fetchall(self):
        return self.connection.rows


class FakeConnection:
    def __init__(self, rows=None, existing_names=None):
        self.rows = rows or []
        self.existing_names = {name.casefold() for name in (existing_names or [])}
        self.statements = []
        self.commits = 0
        self.rollbacks = 0
        self.update_rowcount = 1

    def cursor(self, **_kwargs):
        return FakeCursor(self)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def compound(key=VALID_KEY, cid="123", synonyms=None, iupac="IUPAC"):
    return MODULE.PubChemCompound(
        cid=cid,
        inchi_key=key,
        inchi="InChI=1S/example",
        molecular_formula="C",
        exact_mass=12.0,
        iupac_name=iupac,
        synonyms=synonyms or [],
    )


def response(status, payload=None):
    result = mock.Mock()
    result.status_code = status
    result.headers = {"Content-Type": "application/json"}
    result.json.return_value = payload or {}
    if status >= 400:
        result.raise_for_status.side_effect = requests.HTTPError(str(status))
    return result


class SourceAndSqlTests(unittest.TestCase):
    def test_source_sql_and_default_filter(self):
        connection = FakeConnection()
        MODULE.load_source_inchi_keys(connection, 5, 10, False)
        sql, params = connection.statements[0]
        self.assertIn("FROM rdk.molecules", sql)
        self.assertNotIn("public.molecules", sql)
        self.assertIn("molecule_id > %(start_after_id)s", sql)
        self.assertIn("ORDER BY molecule_id", sql)
        self.assertIn("pubchem_cid IS NULL", sql)
        self.assertIn("LIMIT %(limit)s", sql)
        self.assertFalse(params["refresh_existing"])

    def test_refresh_includes_existing_rows(self):
        connection = FakeConnection()
        MODULE.load_source_inchi_keys(connection, None, None, True)
        self.assertTrue(connection.statements[0][1]["refresh_existing"])

    def test_only_pubchem_cid_is_updated(self):
        connection = FakeConnection()
        MODULE.update_pubchem_cid(connection, 7, compound())
        sql, params = connection.statements[0]
        self.assertEqual(
            sql,
            "UPDATE rdk.molecules SET pubchem_cid = %(cid)s "
            "WHERE molecule_id = %(molecule_id)s",
        )
        self.assertEqual(params, {"cid": "123", "molecule_id": 7})

    def test_script_has_no_fingerprint_write_or_standalone_m_column(self):
        source = SCRIPT_PATH.read_text(encoding="utf-8")
        self.assertNotIn("INSERT INTO rdk.fingerprints", source)
        self.assertNotIn("UPDATE rdk.fingerprints", source)
        self.assertNotRegex(source, r"(?m)^\s*m\s*[,=]")

    def test_refresh_deletes_only_pubchem_names_and_preserves_ckan_match(self):
        connection = FakeConnection(existing_names=["IUPAC"])
        inserted = MODULE.replace_pubchem_names(
            connection, 7, compound(synonyms=["Synonym"]), 100, True
        )
        delete_sql = connection.statements[0][0]
        self.assertIn("source = 'PubChem'", delete_sql)
        self.assertNotIn("source <> 'PubChem'", delete_sql)
        self.assertEqual(inserted, 1)

    def test_duplicate_synonym_variants_are_not_inserted(self):
        connection = FakeConnection()
        inserted = MODULE.replace_pubchem_names(
            connection,
            7,
            compound(synonyms=["Alias", " alias ", "ALIAS"], iupac=None),
            100,
            False,
        )
        self.assertEqual(inserted, 1)


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.client = MODULE.PubChemClient()

    @mock.patch.object(MODULE.time, "sleep")
    def test_404_is_not_found(self, _sleep):
        self.client.session.get = mock.Mock(return_value=response(404))
        with self.assertRaises(MODULE.PubChemNotFound):
            self.client.get_json("https://example.invalid")
        self.assertEqual(self.client.session.get.call_count, 1)

    @mock.patch.object(MODULE.time, "sleep")
    def test_429_and_5xx_are_retried(self, _sleep):
        for status in (429, 500, 502, 503, 504):
            with self.subTest(status=status):
                self.client.session.get = mock.Mock(
                    side_effect=[response(status), response(200, {"ok": True})]
                )
                self.assertEqual(self.client.get_json("https://example.invalid"), {"ok": True})
                self.assertEqual(self.client.session.get.call_count, 2)

    @mock.patch.object(MODULE.time, "sleep")
    def test_400_is_not_retried(self, _sleep):
        self.client.session.get = mock.Mock(return_value=response(400))
        with self.assertRaises(MODULE.PubChemPermanentError):
            self.client.get_json("https://example.invalid")
        self.assertEqual(self.client.session.get.call_count, 1)

    def test_property_request_excludes_smiles_and_uses_cid_synonyms(self):
        property_payload = {"PropertyTable": {"Properties": [{
            "CID": 123, "InChI": "InChI=1S/example", "InChIKey": VALID_KEY,
            "MolecularFormula": "C", "ExactMass": "12", "IUPACName": "IUPAC",
        }]}}
        synonym_payload = {"InformationList": {"Information": [{"Synonym": ["Alias"]}]}}
        self.client.get_json = mock.Mock(side_effect=[property_payload, synonym_payload])
        self.client.fetch_compound(VALID_KEY)
        property_url, synonym_url = [call.args[0] for call in self.client.get_json.call_args_list]
        self.assertNotIn("SMILES", property_url)
        self.assertIn("/cid/123/synonyms/JSON", synonym_url)


class ProcessingTests(unittest.TestCase):
    def run_process(self, rows, compounds, dry_run=False, refresh=False):
        connection = FakeConnection()
        client = mock.Mock()
        client.fetch_compound.side_effect = compounds
        with tempfile.NamedTemporaryFile() as failure_log, \
                mock.patch.object(MODULE, "PubChemClient", return_value=client), \
                mock.patch.object(MODULE.time, "sleep"):
            summary = MODULE.process_molecules(
                connection, rows, dry_run, refresh, 100, failure_log.name
            )
            failure_log.seek(0)
            failures = failure_log.read().decode("utf-8")
        return connection, summary, failures

    def test_full_inchikey_mismatch_fails_without_writes(self):
        rows = [{"source_id": 1, "molecule_id": 1, "inchi_key": VALID_KEY, "pubchem_cid": None}]
        connection, summary, _ = self.run_process(rows, [compound(key=OTHER_KEY)])
        self.assertEqual(summary["failed"], 1)
        self.assertFalse(any(sql.startswith("UPDATE") for sql, _ in connection.statements))

    def test_missing_cid_fails_safely(self):
        rows = [{"source_id": 1, "molecule_id": 1, "inchi_key": VALID_KEY, "pubchem_cid": None}]
        connection, summary, _ = self.run_process(rows, [compound(cid="")])
        self.assertEqual(summary["failed"], 1)
        self.assertEqual(connection.commits, 0)

    def test_dry_run_rolls_back(self):
        rows = [{"source_id": 1, "molecule_id": 1, "inchi_key": VALID_KEY, "pubchem_cid": None}]
        connection, summary, _ = self.run_process(rows, [compound()], dry_run=True)
        self.assertEqual(summary["succeeded"], 1)
        self.assertEqual(connection.commits, 0)
        self.assertEqual(connection.rollbacks, 1)

    def test_failed_molecule_does_not_stop_next(self):
        rows = [
            {"source_id": 1, "molecule_id": 1, "inchi_key": VALID_KEY, "pubchem_cid": None},
            {"source_id": 2, "molecule_id": 2, "inchi_key": VALID_KEY, "pubchem_cid": None},
        ]
        connection, summary, _ = self.run_process(rows, [RuntimeError("failure"), compound()])
        self.assertEqual(summary["failed"], 1)
        self.assertEqual(summary["succeeded"], 1)
        self.assertEqual(connection.commits, 1)

    def test_default_skips_existing_cid_but_refresh_processes_it(self):
        rows = [{"source_id": 1, "molecule_id": 1, "inchi_key": VALID_KEY, "pubchem_cid": "123"}]
        _, summary, _ = self.run_process(rows, [], refresh=False)
        self.assertEqual(summary["skipped"], 1)
        connection, summary, _ = self.run_process(rows, [compound()], refresh=True)
        self.assertEqual(summary["succeeded"], 1)
        self.assertEqual(connection.commits, 1)

    def test_404_is_recorded_as_not_found(self):
        rows = [{"source_id": 9, "molecule_id": 9, "inchi_key": VALID_KEY, "pubchem_cid": None}]
        _, summary, failures = self.run_process(rows, [MODULE.PubChemNotFound()])
        self.assertEqual(summary["failed"], 1)
        self.assertIn("9\t" + VALID_KEY + "\tNo PubChem compound found", failures)


if __name__ == "__main__":
    unittest.main()

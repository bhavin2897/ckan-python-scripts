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
        bad_response = response(
            400,
            {"Fault": {"Code": "PUGREST.BadRequest", "Message": "Invalid property"}},
        )
        self.client.session.get = mock.Mock(return_value=bad_response)
        with self.assertRaisesRegex(
            MODULE.PubChemPermanentError,
            "PubChem HTTP 400: PUGREST.BadRequest: Invalid property",
        ):
            self.client.get_json("https://example.invalid")
        self.assertEqual(self.client.session.get.call_count, 1)

    def test_cid_request_is_first_and_deduplicates_in_order(self):
        self.client.get_json = mock.Mock(
            return_value={"IdentifierList": {"CID": [2734543, 71463877, 2734543]}}
        )
        cids = self.client.fetch_cids_by_inchi_key(" KEY ")
        self.assertEqual(cids, ["2734543", "71463877"])
        url = self.client.get_json.call_args.args[0]
        self.assertIn("/inchikey/%20KEY%20/cids/JSON", url)

    def test_no_cid_result_is_not_found(self):
        self.client.get_json = mock.Mock(return_value={"IdentifierList": {"CID": []}})
        with self.assertRaises(MODULE.PubChemNotFound):
            self.client.fetch_cids_by_inchi_key(VALID_KEY)

    def test_property_request_has_exact_valid_property_list(self):
        self.client.get_json = mock.Mock(
            return_value={"PropertyTable": {"Properties": [{"InChIKey": VALID_KEY}]}}
        )
        row = self.client.fetch_properties_by_cid("2734543")
        self.assertEqual(row["InChIKey"], VALID_KEY)
        url = self.client.get_json.call_args.args[0]
        self.assertIn(
            "/cid/2734543/property/"
            "InChI,InChIKey,MolecularFormula,ExactMass,IUPACName/JSON",
            url,
        )
        self.assertNotIn("/property/CID,", url)
        self.assertNotIn("SMILES", url)

    def test_empty_property_response_has_clear_error(self):
        self.client.get_json = mock.Mock(return_value={"PropertyTable": {}})
        with self.assertRaisesRegex(ValueError, "no property row for CID 123"):
            self.client.fetch_properties_by_cid("123")

    def test_single_exact_cid_is_selected_without_response_cid(self):
        self.client.get_json = mock.Mock(side_effect=[
            {"IdentifierList": {"CID": [2734543]}},
            {"PropertyTable": {"Properties": [{
                "InChI": "InChI=1S/example", "InChIKey": VALID_KEY,
            }]}},
            {"InformationList": {"Information": [{"Synonym": ["Alias"]}]}},
        ])
        result = self.client.fetch_compound("  " + VALID_KEY.lower() + "  ")
        self.assertEqual(result.cid, "2734543")
        self.assertEqual(result.synonyms, ["Alias"])
        urls = [call.args[0] for call in self.client.get_json.call_args_list]
        self.assertIn("/inchikey/" + VALID_KEY + "/cids/JSON", urls[0])
        self.assertIn("/cid/2734543/property/", urls[1])
        self.assertIn("/cid/2734543/synonyms/JSON", urls[2])

    def test_multiple_cids_are_inspected_and_second_exact_match_wins(self):
        self.client.fetch_cids_by_inchi_key = mock.Mock(
            return_value=["2734543", "71463877", "163198950"]
        )
        self.client.fetch_properties_by_cid = mock.Mock(side_effect=[
            {"InChI": "InChI=1S/wrong", "InChIKey": OTHER_KEY},
            {"InChI": "InChI=1S/match", "InChIKey": VALID_KEY},
        ])
        self.client.fetch_synonyms = mock.Mock(return_value=["Matched alias"])

        result = self.client.fetch_compound(VALID_KEY)

        self.assertEqual(result.cid, "71463877")
        self.assertEqual(
            self.client.fetch_properties_by_cid.call_args_list,
            [mock.call("2734543"), mock.call("71463877")],
        )
        self.client.fetch_synonyms.assert_called_once_with(cid="71463877")

    def test_no_exact_candidate_match_fails_without_synonym_request(self):
        self.client.fetch_cids_by_inchi_key = mock.Mock(return_value=["1", "2"])
        self.client.fetch_properties_by_cid = mock.Mock(side_effect=[
            {"InChI": "InChI=1S/one", "InChIKey": OTHER_KEY},
            {"InChI": "InChI=1S/two", "InChIKey": "ZZZZZZZZZZZZZZ-YYYYYYYYYY-X"},
        ])
        self.client.fetch_synonyms = mock.Mock()

        with self.assertRaisesRegex(
            ValueError,
            "No PubChem CID returned an exact complete InChIKey match",
        ):
            self.client.fetch_compound(VALID_KEY)

        self.assertEqual(self.client.fetch_properties_by_cid.call_count, 2)
        self.client.fetch_synonyms.assert_not_called()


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

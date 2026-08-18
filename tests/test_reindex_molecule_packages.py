import importlib.util
import json
import pathlib
import runpy
import sys
import types

import pytest


SCRIPT_PATH = (
    pathlib.Path(__file__).parents[1]
    / "ckan-python-scripts" / "dev" / "reindex_molecule_packages.py"
)
WRAPPER_PATH = SCRIPT_PATH.with_name("reindex_molecule.py")
SPEC = importlib.util.spec_from_file_location("reindex_molecule_packages", str(SCRIPT_PATH))
SCRIPT = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SCRIPT)


class StatusError(Exception):
    def __init__(self, status_code, message):
        Exception.__init__(self, message)
        self.status_code = status_code


class FakeCKAN(object):
    def __init__(self, packages, patch_effects=None, page_size=None):
        self.packages = packages
        self.patch_effects = list(patch_effects or [])
        self.page_size = page_size
        self.calls = []
        self.closed = False

    def call_action(self, action, data_dict=None, requests_kwargs=None):
        self.calls.append((action, dict(data_dict or {}), dict(requests_kwargs or {})))
        if action == "package_search":
            start = data_dict["start"]
            rows = data_dict["rows"]
            if self.page_size is not None:
                rows = min(rows, self.page_size)
            return {
                "count": len(self.packages),
                "results": self.packages[start:start + rows],
            }
        if self.patch_effects:
            effect = self.patch_effects.pop(0)
            if isinstance(effect, BaseException):
                raise effect
        return {"success": True}

    def close(self):
        self.closed = True


def packages(count):
    return [
        {"id": "id-{0:03d}".format(index), "name": "pkg-{0:03d}".format(index)}
        for index in range(count)
    ]


@pytest.fixture(autouse=True)
def configured_environment(monkeypatch):
    monkeypatch.setenv("CKAN_URL", "https://example.invalid")
    monkeypatch.setenv("CKAN_API_TOKEN", "secret-test-token")


def run_main(client, arguments=None):
    return SCRIPT.main(arguments or [], client_factory=lambda url, token: client)


def patch_calls(client):
    return [call for call in client.calls if call[0] == "package_patch"]


def search_calls(client):
    return [call for call in client.calls if call[0] == "package_search"]


def test_help_causes_no_api_calls():
    created = []
    with pytest.raises(SystemExit) as exit_info:
        SCRIPT.main(["--help"], client_factory=lambda url, token: created.append(1))
    assert exit_info.value.code == 0
    assert created == []


def test_primary_and_wrapper_sources_compile():
    compile(SCRIPT_PATH.read_text(), str(SCRIPT_PATH), "exec")
    compile(WRAPPER_PATH.read_text(), str(WRAPPER_PATH), "exec")


def test_default_invocation_is_dry_run(capsys):
    client = FakeCKAN(packages(2))
    assert run_main(client) == 0
    assert patch_calls(client) == []
    assert "DRY RUN: zero package_patch calls performed" in capsys.readouterr().out


def test_explicit_dry_run_makes_zero_patch_calls():
    client = FakeCKAN(packages(3))
    assert run_main(client, ["--dry-run"]) == 0
    assert patch_calls(client) == []


def test_limit_selects_exactly_five(tmp_path):
    client = FakeCKAN(packages(8))
    snapshot = tmp_path / "snapshot.jsonl"
    assert run_main(client, ["--dry-run", "--limit", "5", "--snapshot-file", str(snapshot)]) == 0
    records = [json.loads(line) for line in snapshot.read_text().splitlines()]
    assert len([record for record in records if record["record_type"] == "package"]) == 5


def test_pagination_finishes_before_first_patch():
    client = FakeCKAN(packages(5), page_size=2)
    assert run_main(client, ["--execute", "--rows-per-request", "2"]) == 0
    actions = [call[0] for call in client.calls]
    first_patch = actions.index("package_patch")
    assert all(action == "package_search" for action in actions[:first_patch])
    assert actions[:first_patch] == ["package_search"] * 3


def test_duplicate_package_ids_are_patched_once():
    duplicate_scope = [
        {"id": "same-id", "name": "alpha"},
        {"id": "same-id", "name": "alpha-copy"},
        {"id": "other-id", "name": "beta"},
    ]
    client = FakeCKAN(duplicate_scope)
    assert run_main(client, ["--execute"]) == 0
    assert [call[1]["id"] for call in patch_calls(client)] == ["same-id", "other-id"]


def test_search_requests_only_active_molecules_with_deterministic_sort():
    client = FakeCKAN(packages(1))
    assert run_main(client) == 0
    data = search_calls(client)[0][1]
    assert data["fq"] == "type:molecule AND state:active"
    assert data["sort"] == "name asc"
    assert set(data) == {"fq", "sort", "start", "rows"}


def test_start_after_is_deterministic():
    client = FakeCKAN(list(reversed(packages(5))))
    assert run_main(client, ["--execute", "--start-after", "pkg-001"]) == 0
    assert [call[1]["id"] for call in patch_calls(client)] == [
        "id-002", "id-003", "id-004"
    ]


def test_execute_performs_id_only_package_patch_with_timeout():
    client = FakeCKAN(packages(1))
    assert run_main(client, ["--execute", "--request-timeout", "12.5"]) == 0
    assert patch_calls(client) == [
        ("package_patch", {"id": "id-000"}, {"timeout": 12.5})
    ]


def test_resume_state_skips_completed_packages(tmp_path):
    state = tmp_path / "state.txt"
    state.write_text("id-000\n")
    client = FakeCKAN(packages(2))
    assert run_main(client, ["--execute", "--state-file", str(state)]) == 0
    assert [call[1]["id"] for call in patch_calls(client)] == ["id-001"]
    assert state.read_text().splitlines() == ["id-000", "id-001"]


def test_temporary_failures_are_retried(monkeypatch):
    monkeypatch.setattr(SCRIPT.time, "sleep", lambda seconds: None)
    client = FakeCKAN(packages(1), [StatusError(503, "unavailable"), None])
    assert run_main(client, ["--execute", "--max-retries", "2", "--retry-delay", "0"]) == 0
    assert len(patch_calls(client)) == 2


def test_permanent_failure_is_logged_without_retry(tmp_path):
    failure_log = tmp_path / "failures.jsonl"
    client = FakeCKAN(packages(2), [StatusError(403, "forbidden")])
    result = run_main(client, [
        "--execute", "--continue-on-error", "--max-retries", "20",
        "--failure-log", str(failure_log),
    ])
    assert result == 1
    assert len(patch_calls(client)) == 2
    failure = json.loads(failure_log.read_text())
    assert failure["package_id"] == "id-000"
    assert failure["package_name"] == "pkg-000"
    assert failure["attempt_count"] == 1
    assert failure["error_type"] == "StatusError"
    assert failure["error_message"] == "forbidden"
    assert failure["timestamp"].endswith("Z")


def test_ctrl_c_leaves_usable_state_file(tmp_path):
    state = tmp_path / "state.txt"
    client = FakeCKAN(packages(2), [None, KeyboardInterrupt()])
    assert run_main(client, ["--execute", "--state-file", str(state)]) == 130
    assert state.read_text().splitlines() == ["id-000"]

    resumed = FakeCKAN(packages(2))
    assert run_main(resumed, ["--execute", "--state-file", str(state)]) == 0
    assert [call[1]["id"] for call in patch_calls(resumed)] == ["id-001"]


@pytest.mark.parametrize("missing", ["CKAN_URL", "CKAN_API_TOKEN"])
def test_missing_environment_produces_clear_error(monkeypatch, capsys, missing):
    monkeypatch.delenv(missing)
    with pytest.raises(SystemExit) as exit_info:
        SCRIPT.main([], client_factory=lambda url, token: pytest.fail("client created"))
    assert exit_info.value.code == 2
    assert missing in capsys.readouterr().err


def test_existing_snapshot_is_reused_for_safe_resume(tmp_path):
    snapshot = tmp_path / "snapshot.jsonl"
    first = FakeCKAN(packages(3))
    args = ["--limit", "2", "--snapshot-file", str(snapshot)]
    assert run_main(first, args) == 0

    changed_server = FakeCKAN(packages(10))
    assert run_main(changed_server, ["--execute"] + args) == 0
    assert search_calls(changed_server) == []
    assert [call[1]["id"] for call in patch_calls(changed_server)] == ["id-000", "id-001"]


def test_compatibility_wrapper_preserves_cli_arguments(monkeypatch):
    observed = []
    fake_module = types.ModuleType("reindex_molecule_packages")

    def fake_main():
        observed.append(list(sys.argv[1:]))
        return 0

    fake_module.main = fake_main
    monkeypatch.setitem(sys.modules, "reindex_molecule_packages", fake_module)
    monkeypatch.setattr(sys, "argv", [str(WRAPPER_PATH), "--dry-run", "--limit", "5"])
    with pytest.raises(SystemExit) as exit_info:
        runpy.run_path(str(WRAPPER_PATH), run_name="__main__")
    assert exit_info.value.code == 0
    assert observed == [["--dry-run", "--limit", "5"]]

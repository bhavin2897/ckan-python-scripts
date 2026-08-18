#!/usr/bin/env python3
"""Safely trigger CKAN indexing hooks for active molecule packages.

The complete package_search result is collected before any package is patched.
Writes are opt-in with --execute; the default is a dry run.
"""

from __future__ import print_function

import argparse
import ast
import datetime
import json
import os
import sys
import time


DEFAULT_ROWS_PER_REQUEST = 1000
DEFAULT_PROGRESS_EVERY = 100
DEFAULT_MAX_RETRIES = 3
DEFAULT_RETRY_DELAY = 5.0
DEFAULT_REQUEST_TIMEOUT = 60.0


def build_parser():
    parser = argparse.ArgumentParser(
        description=(
            "Trigger CKAN package_patch indexing hooks for active molecule "
            "packages. The default is a dry run."
        )
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="Inspect and snapshot the selection without patching (default).",
    )
    mode.add_argument(
        "--execute",
        action="store_true",
        help="Patch the selected packages sequentially.",
    )
    parser.add_argument("--limit", type=positive_int, help="Select at most N packages.")
    parser.add_argument(
        "--start-after",
        metavar="PACKAGE_NAME",
        help="Select packages whose name sorts after PACKAGE_NAME.",
    )
    parser.add_argument(
        "--rows-per-request",
        type=positive_int,
        default=DEFAULT_ROWS_PER_REQUEST,
        metavar="N",
        help="package_search page size (default: %(default)s).",
    )
    parser.add_argument(
        "--progress-every",
        type=positive_int,
        default=DEFAULT_PROGRESS_EVERY,
        metavar="N",
        help="Print progress every N processed packages (default: %(default)s).",
    )
    parser.add_argument(
        "--continue-on-error",
        action="store_true",
        help="Continue after a package fails permanently or exhausts retries.",
    )
    parser.add_argument(
        "--max-retries",
        type=nonnegative_int,
        default=DEFAULT_MAX_RETRIES,
        metavar="N",
        help="Retries after a temporary failure (default: %(default)s).",
    )
    parser.add_argument(
        "--retry-delay",
        type=nonnegative_float,
        default=DEFAULT_RETRY_DELAY,
        metavar="SECONDS",
        help="Delay between retries (default: %(default)s).",
    )
    parser.add_argument(
        "--request-timeout",
        type=positive_float,
        default=DEFAULT_REQUEST_TIMEOUT,
        metavar="SECONDS",
        help="HTTP timeout for each API request (default: %(default)s).",
    )
    parser.add_argument(
        "--snapshot-file",
        metavar="PATH",
        help=(
            "Write the selected snapshot as JSON Lines, or reuse it if PATH "
            "already exists."
        ),
    )
    parser.add_argument(
        "--state-file",
        metavar="PATH",
        help="Append each successfully patched package ID to PATH.",
    )
    parser.add_argument(
        "--failure-log",
        metavar="PATH",
        help="Append failed package details as JSON Lines to PATH.",
    )
    return parser


def positive_int(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def nonnegative_int(value):
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must be at least 0")
    return number


def positive_float(value):
    number = float(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return number


def nonnegative_float(value):
    number = float(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must be at least 0")
    return number


def required_environment():
    missing = [
        name for name in ("CKAN_URL", "CKAN_API_TOKEN")
        if not os.environ.get(name, "").strip()
    ]
    if missing:
        raise RuntimeError(
            "Missing required environment variable(s): {0}".format(
                ", ".join(missing)
            )
        )
    return os.environ["CKAN_URL"].strip(), os.environ["CKAN_API_TOKEN"].strip()


def create_client(url, api_token):
    from ckanapi import RemoteCKAN

    return RemoteCKAN(url, apikey=api_token)


def utc_timestamp():
    value = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    return value.isoformat().replace("+00:00", "Z")


def exception_status(exc):
    response = getattr(exc, "response", None)
    response_status = getattr(response, "status_code", None)
    if response_status is not None:
        return int(response_status)
    for attribute in ("status_code", "status", "code"):
        value = getattr(exc, attribute, None)
        if isinstance(value, int):
            return value
    try:
        value = ast.literal_eval(str(exc))
        if isinstance(value, (list, tuple)) and len(value) > 1:
            if isinstance(value[1], int):
                return value[1]
    except (SyntaxError, ValueError):
        pass
    return None


def is_temporary_error(exc):
    for error_class in type(exc).__mro__:
        if error_class.__module__.startswith("requests.") and error_class.__name__ in (
            "ConnectionError", "Timeout"
        ):
            return True
    if isinstance(exc, (ConnectionError, TimeoutError)):
        return True
    status = exception_status(exc)
    return status == 429 or (status is not None and 500 <= status <= 599)


def call_with_retries(call, max_retries, retry_delay, sleep=time.sleep):
    attempt = 0
    while True:
        attempt += 1
        try:
            return call(), attempt
        except KeyboardInterrupt:
            raise
        except Exception as exc:
            if not is_temporary_error(exc) or attempt > max_retries:
                raise AttemptError(exc, attempt)
            print(
                "Temporary {0}; retrying attempt {1}/{2} in {3:g}s: {4}".format(
                    type(exc).__name__, attempt + 1, max_retries + 1,
                    retry_delay, exc
                ),
                file=sys.stderr,
            )
            sleep(retry_delay)


class AttemptError(Exception):
    def __init__(self, original, attempts):
        Exception.__init__(self, str(original))
        self.original = original
        self.attempts = attempts


def fetch_complete_scope(ckan, rows_per_request, request_timeout,
                         max_retries, retry_delay):
    packages = []
    seen = set()
    start = 0
    total = None
    while total is None or start < total:
        data_dict = {
            "fq": "type:molecule AND state:active",
            "sort": "name asc",
            "start": start,
            "rows": rows_per_request,
        }

        def search_page():
            return ckan.call_action(
                "package_search",
                data_dict=data_dict,
                requests_kwargs={"timeout": request_timeout},
            )

        result, unused_attempts = call_with_retries(
            search_page, max_retries, retry_delay
        )
        del unused_attempts
        total = int(result.get("count", 0))
        results = result.get("results", [])
        for package in results:
            package_id = package["id"]
            if package_id in seen:
                continue
            seen.add(package_id)
            packages.append({"id": package_id, "name": package["name"]})
        if not results:
            break
        start += len(results)
    packages.sort(key=lambda item: (item["name"], item["id"]))
    return total or 0, packages


def select_packages(packages, start_after=None, limit=None):
    selected = packages
    if start_after is not None:
        selected = [item for item in selected if item["name"] > start_after]
    if limit is not None:
        selected = selected[:limit]
    return selected


def snapshot_metadata(total_active, args):
    return {
        "record_type": "metadata",
        "total_active": total_active,
        "start_after": args.start_after,
        "limit": args.limit,
    }


def write_snapshot(path, total_active, selected, args):
    parent = os.path.dirname(os.path.abspath(path))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent)
    temporary = path + ".tmp"
    with open(temporary, "w") as output:
        output.write(json.dumps(snapshot_metadata(total_active, args), sort_keys=True))
        output.write("\n")
        for package in selected:
            record = dict(package)
            record["record_type"] = "package"
            output.write(json.dumps(record, sort_keys=True))
            output.write("\n")
        output.flush()
        os.fsync(output.fileno())
    os.replace(temporary, path)


def read_snapshot(path, args):
    metadata = None
    packages = []
    seen = set()
    with open(path) as source:
        for line_number, line in enumerate(source, 1):
            if not line.strip():
                continue
            record = json.loads(line)
            if record.get("record_type") == "metadata":
                if metadata is not None:
                    raise ValueError("snapshot contains multiple metadata records")
                metadata = record
                continue
            if record.get("record_type") != "package":
                raise ValueError("invalid snapshot record on line {0}".format(line_number))
            package_id = record["id"]
            if package_id not in seen:
                seen.add(package_id)
                packages.append({"id": package_id, "name": record["name"]})
    if metadata is None:
        raise ValueError("snapshot has no metadata record")
    if metadata.get("start_after") != args.start_after or metadata.get("limit") != args.limit:
        raise ValueError(
            "snapshot selection does not match --start-after/--limit; use the "
            "same options or choose a new snapshot file"
        )
    return int(metadata["total_active"]), packages


def load_completed(path):
    if not path or not os.path.exists(path):
        return set()
    completed = set()
    with open(path) as source:
        for line in source:
            package_id = line.strip()
            if package_id:
                completed.add(package_id)
    return completed


def open_append(path):
    if not path:
        return None
    parent = os.path.dirname(os.path.abspath(path))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent)
    return open(path, "a")


def append_completed(state_output, package_id):
    if state_output is None:
        return
    state_output.write(package_id + "\n")
    state_output.flush()
    os.fsync(state_output.fileno())


def append_failure(failure_output, package, attempt_error):
    if failure_output is None:
        return
    record = {
        "package_id": package["id"],
        "package_name": package["name"],
        "attempt_count": attempt_error.attempts,
        "error_type": type(attempt_error.original).__name__,
        "error_message": str(attempt_error.original),
        "timestamp": utc_timestamp(),
    }
    failure_output.write(json.dumps(record, sort_keys=True) + "\n")
    failure_output.flush()


def print_scope(total_active, selected):
    print("Total active molecule count: {0}".format(total_active))
    print("Selected count: {0}".format(len(selected)))
    if selected:
        print(
            "First selected package: {0} ({1})".format(
                selected[0]["name"], selected[0]["id"]
            )
        )
        print(
            "Last selected package: {0} ({1})".format(
                selected[-1]["name"], selected[-1]["id"]
            )
        )
    else:
        print("First selected package: none")
        print("Last selected package: none")


def print_progress(processed, total, succeeded, skipped, failed):
    print(
        "Processed {0}/{1}; succeeded={2}; skipped={3}; failed={4}".format(
            processed, total, succeeded, skipped, failed
        )
    )


def execute_snapshot(ckan, selected, args):
    completed = load_completed(args.state_file)
    succeeded = 0
    skipped = 0
    failed = 0
    interrupted = False
    state_output = open_append(args.state_file)
    failure_output = open_append(args.failure_log)
    total = len(selected)
    try:
        for package in selected:
            package_id = package["id"]
            if package_id in completed:
                skipped += 1
            else:
                def patch_package():
                    return ckan.call_action(
                        "package_patch",
                        data_dict={"id": package_id},
                        requests_kwargs={"timeout": args.request_timeout},
                    )

                try:
                    unused_result, unused_attempts = call_with_retries(
                        patch_package, args.max_retries, args.retry_delay
                    )
                    del unused_result, unused_attempts
                    succeeded += 1
                    completed.add(package_id)
                    append_completed(state_output, package_id)
                except AttemptError as exc:
                    failed += 1
                    append_failure(failure_output, package, exc)
                    print(
                        "FAILED {0} ({1}) after {2} attempt(s): {3}".format(
                            package["name"], package_id, exc.attempts,
                            exc.original
                        ),
                        file=sys.stderr,
                    )
                    if not args.continue_on_error:
                        break
            processed = succeeded + skipped + failed
            if processed % args.progress_every == 0:
                print_progress(processed, total, succeeded, skipped, failed)
    except KeyboardInterrupt:
        interrupted = True
        print("Interrupted by Ctrl+C; saved completed package state.", file=sys.stderr)
    finally:
        if state_output is not None:
            state_output.close()
        if failure_output is not None:
            failure_output.close()
    processed = succeeded + skipped + failed
    print_progress(processed, total, succeeded, skipped, failed)
    return 130 if interrupted else (1 if failed else 0)


def main(argv=None, client_factory=create_client):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        url, api_token = required_environment()
    except RuntimeError as exc:
        parser.error(str(exc))

    ckan = client_factory(url, api_token)
    try:
        if args.snapshot_file and os.path.exists(args.snapshot_file):
            total_active, selected = read_snapshot(args.snapshot_file, args)
            print("Using existing snapshot: {0}".format(args.snapshot_file))
        else:
            total_active, complete_scope = fetch_complete_scope(
                ckan,
                args.rows_per_request,
                args.request_timeout,
                args.max_retries,
                args.retry_delay,
            )
            selected = select_packages(
                complete_scope, args.start_after, args.limit
            )
            if args.snapshot_file:
                write_snapshot(args.snapshot_file, total_active, selected, args)
                print("Wrote snapshot: {0}".format(args.snapshot_file))
        print_scope(total_active, selected)
        if not args.execute:
            print("DRY RUN: zero package_patch calls performed")
            return 0
        return execute_snapshot(ckan, selected, args)
    except (IOError, OSError, ValueError, AttemptError) as exc:
        print("ERROR: {0}".format(exc), file=sys.stderr)
        return 2
    finally:
        close = getattr(ckan, "close", None)
        if callable(close):
            close()


if __name__ == "__main__":
    sys.exit(main())

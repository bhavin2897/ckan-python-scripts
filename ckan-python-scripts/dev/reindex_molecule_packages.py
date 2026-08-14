#!/usr/bin/env python3
"""Refresh only active CKAN molecule packages in the Solr index.

Run this with CKAN's virtual-environment Python. The script loads the CKAN
application configuration and enabled plugins (including
``before_dataset_index`` hooks)::

    /usr/lib/ckan/default/bin/python reindex_molecule_packages.py \
      -c /etc/ckan/default/ckan.ini

The command above is a dry run. Add ``--execute`` after the script name to
perform the refresh. This script never clears the complete Solr index.
"""

from __future__ import print_function

import argparse
import logging
import sys
import time

LOG = logging.getLogger("reindex_molecule_packages")


def parse_args():
    parser = argparse.ArgumentParser(
        description="Refresh active CKAN molecule packages in Solr."
    )
    parser.add_argument(
        "-c",
        "--config",
        required=True,
        help="Absolute path to the CKAN ini file.",
    )
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Perform the rebuild. Without this option, only list the scope.",
    )
    parser.add_argument(
        "--package-type",
        default="molecule",
        help="Exact value in package.type (default: molecule).",
    )
    parser.add_argument(
        "--required-plugin",
        default="chemstructure_search",
        help=(
            "Refuse execution unless this plugin is enabled in ckan.plugins "
            "(default: chemstructure_search)."
        ),
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Process at most this many packages (useful for a canary run).",
    )
    parser.add_argument(
        "--start-after",
        default=None,
        help="Resume after this package name (exclusive).",
    )
    parser.add_argument(
        "--continue-on-error",
        action="store_true",
        help="Continue with later packages after an indexing failure.",
    )
    parser.add_argument(
        "--progress-every",
        type=int,
        default=100,
        help="Print progress after this many packages (default: 100).",
    )
    args = parser.parse_args()

    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be at least 1")
    if args.progress_every < 1:
        parser.error("--progress-every must be at least 1")
    return args


def enabled_plugins(config):
    value = config.get("ckan.plugins", "")
    if isinstance(value, str):
        return value.split()
    return list(value or [])


def molecule_query(model, package_type, start_after=None):
    query = (
        model.Session.query(model.Package.id, model.Package.name)
        .filter(model.Package.type == package_type)
        .filter(model.Package.state == "active")
        .order_by(model.Package.name.asc(), model.Package.id.asc())
    )
    if start_after:
        query = query.filter(model.Package.name > start_after)
    return query


def main():
    args = parse_args()

    # Import and initialize CKAN only after parsing arguments. make_app loads
    # the ini file, establishes the model configuration and activates plugins.
    from ckan.config.middleware import make_app

    make_app(args.config)

    import ckan.lib.search as search
    import ckan.model as model
    from ckan.common import config

    plugins = enabled_plugins(config)

    query = molecule_query(model, args.package_type, args.start_after)
    total = query.count()
    selected = min(total, args.limit) if args.limit is not None else total

    print("Package type : {0}".format(args.package_type))
    print("Active rows  : {0}".format(total))
    print("Selected rows: {0}".format(selected))
    if args.start_after:
        print("Start after  : {0}".format(args.start_after))
    if args.limit is not None:
        query = query.limit(args.limit)

    if not args.execute:
        print("DRY RUN: no Solr documents were changed.")
        print("Add --execute to refresh the selected packages.")
        return 0

    if args.required_plugin and args.required_plugin not in plugins:
        print(
            "ERROR: required plugin '{0}' is not enabled in ckan.plugins.".format(
                args.required_plugin
            ),
            file=sys.stderr,
        )
        print("Enabled plugins: {0}".format(" ".join(plugins)), file=sys.stderr)
        return 2

    if selected == 0:
        print("Nothing to reindex.")
        return 0

    started = time.time()
    succeeded = 0
    failures = []

    # yield_per avoids loading every package row into memory on a large portal.
    for package_id, package_name in query.yield_per(100):
        try:
            # Rebuild only this document. CKAN runs IBeforeDatasetIndex hooks,
            # so molecule synonyms are added by chemstructure_search here.
            search.rebuild(package_id)
            succeeded += 1
        except Exception as exc:  # keep the package identity in the report
            LOG.exception("Failed to reindex package %s (%s)", package_name, package_id)
            failures.append((package_id, package_name, str(exc)))
            if not args.continue_on_error:
                break

        processed = succeeded + len(failures)
        if processed % args.progress_every == 0:
            print(
                "Processed {0}/{1}; succeeded={2}; failed={3}".format(
                    processed, selected, succeeded, len(failures)
                )
            )

    elapsed = time.time() - started
    print(
        "Finished in {0:.1f}s; succeeded={1}; failed={2}".format(
            elapsed, succeeded, len(failures)
        )
    )
    for package_id, package_name, error in failures:
        print(
            "FAILED {0} ({1}): {2}".format(package_name, package_id, error),
            file=sys.stderr,
        )
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

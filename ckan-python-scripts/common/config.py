"""Environment-only configuration for standalone CKAN scripts."""

import os


class MissingEnvironmentError(RuntimeError):
    """Raised without including any configured secret values."""


def require_environment(*names):
    """Return required, non-empty variables or name the missing variables."""
    missing = [name for name in names if not os.environ.get(name, "").strip()]
    if missing:
        raise MissingEnvironmentError(
            "Missing required environment variable(s): {}".format(
                ", ".join(missing)
            )
        )
    return {name: os.environ[name].strip() for name in names}


def ckan_api_config(require_source_id=False):
    names = ["CKAN_URL", "CKAN_API_TOKEN"]
    if require_source_id:
        names.append("CKAN_SOURCE_ID")
    return require_environment(*names)

import importlib.metadata


_original_distribution = importlib.metadata.distribution
_original_version = importlib.metadata.version


class _FallbackDistribution:
    version = "0.0"


def _safe_distribution(distribution_name):
    try:
        return _original_distribution(distribution_name)
    except importlib.metadata.PackageNotFoundError:
        if distribution_name == "streamlit":
            return _FallbackDistribution()
        raise


def _safe_version(distribution_name):
    try:
        return _original_version(distribution_name)
    except importlib.metadata.PackageNotFoundError:
        if distribution_name == "streamlit":
            return "0.0"
        raise


importlib.metadata.distribution = _safe_distribution
importlib.metadata.version = _safe_version

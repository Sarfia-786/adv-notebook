"""SurrealDB repository, offline image digest validation, and manifest renderer for R41-F31."""

from __future__ import annotations

import ipaddress
import re
from typing import Any, Optional
from urllib.parse import urlparse

import yaml

from core.prod_kernel import SurrealStateRepository, canonical_json, sha256_hex
from deploy.sovereign.air_gapped_sovereign_docker_helm_bundle_schema import (
    FEATURE_ID,
    TABLE_NAME,
)
from open_notebook.exceptions import InvalidInputError

_SHA256_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
_BLOCKED_HOSTS = frozenset({"localhost", "127.0.0.1", "0.0.0.0", "::1"})


def validate_pinned_image_digests(digests: list[str]) -> list[str]:
    """Require strict sha256:<64-hex> immutable digests for air-gapped sovereignty."""
    cleaned: list[str] = []
    for d in digests:
        val = d.strip().lower()
        if not _SHA256_DIGEST_RE.match(val):
            raise InvalidInputError(
                f"Air-gapped image digest '{d}' must match 'sha256:<64 lowercase hex>'."
            )
        cleaned.append(val)
    return sorted(set(cleaned))


def validate_mirror_registry_url(url: str) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme != "https" or not parsed.hostname:
        raise InvalidInputError("mirror_registry_url must be a valid https:// URL.")
    host = parsed.hostname.lower().rstrip(".")
    if host in _BLOCKED_HOSTS or host.endswith((".local", ".internal", ".localhost")):
        raise InvalidInputError(f"SSRF blocked for mirror_registry_url host '{host}'.")
    try:
        ip = ipaddress.ip_address(host)
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
        ):
            raise InvalidInputError(
                f"SSRF blocked for non-public IP '{host}' in mirror_registry_url."
            )
    except ValueError:
        pass
    return url.strip()


def render_sovereign_manifests(
    *,
    release_version: str,
    target_cluster: str,
    air_gapped: bool,
    pinned_digests: list[str],
    mirror_registry_url: Optional[str] = None,
) -> dict[str, str]:
    """Deterministically render Helm Chart.yaml, values.yaml, docker-compose.yml, and SHA256SUMS."""
    sorted_digests = sorted(pinned_digests)
    pinned_refs = [f"image@{d}" for d in sorted_digests]

    chart_obj: dict[str, Any] = {
        "apiVersion": "v2",
        "name": "open-notebook-sovereign",
        "description": "Air-gapped sovereign deployment bundle for Open Notebook",
        "type": "application",
        "version": release_version,
        "appVersion": release_version,
    }
    values_obj: dict[str, Any] = {
        "releaseVersion": release_version,
        "targetCluster": target_cluster,
        "airGapped": air_gapped,
        "egressPolicy": "deny" if air_gapped else "restricted",
        "images": pinned_refs,
    }
    if mirror_registry_url:
        values_obj["mirrorRegistryUrl"] = mirror_registry_url

    compose_obj: dict[str, Any] = {
        "version": "3.9",
        "services": {
            "open-notebook": {
                "image": pinned_refs[0] if pinned_refs else "",
                "restart": "unless-stopped",
                "environment": {
                    "AIR_GAPPED": "true" if air_gapped else "false",
                    "EGRESS_POLICY": "deny" if air_gapped else "restricted",
                    "TARGET_CLUSTER": target_cluster,
                    "RELEASE_VERSION": release_version,
                },
                "networks": ["sovereign_internal"],
            }
        },
        "networks": {
            "sovereign_internal": {
                "driver": "bridge",
                "internal": air_gapped,
            }
        },
    }

    chart_yaml = yaml.safe_dump(chart_obj, sort_keys=True, default_flow_style=False)
    values_yaml = yaml.safe_dump(values_obj, sort_keys=True, default_flow_style=False)
    compose_yaml = yaml.safe_dump(compose_obj, sort_keys=True, default_flow_style=False)

    rendered_core: dict[str, str] = {
        "Chart.yaml": chart_yaml,
        "values.yaml": values_yaml,
        "docker-compose.yml": compose_yaml,
    }
    checksum_lines = [
        f"{sha256_hex(rendered_core[name])}  {name}"
        for name in sorted(rendered_core.keys())
    ]
    sha256sums = "\n".join(checksum_lines) + "\n"
    return {
        **rendered_core,
        "SHA256SUMS": sha256sums,
    }


def compute_gitops_manifest_digest(
    *,
    release_version: str,
    target_cluster: str,
    air_gapped: bool,
    pinned_digests: list[str],
    rendered_manifests: Optional[dict[str, str]] = None,
) -> str:
    payload: dict[str, Any] = {
        "release_version": release_version,
        "target_cluster": target_cluster,
        "air_gapped": air_gapped,
        "pinned_digests": pinned_digests,
    }
    if rendered_manifests is not None:
        payload["rendered_manifests"] = {
            k: rendered_manifests[k] for k in sorted(rendered_manifests.keys())
        }
    return sha256_hex(canonical_json(payload))


class SovereignDeployRepository(SurrealStateRepository):
    """Live SurrealDB repository for R41-F31 sovereign GitOps deployment releases."""

    def __init__(self) -> None:
        super().__init__(table_name=TABLE_NAME, feature_id=FEATURE_ID)

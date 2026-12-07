# SPDX-License-Identifier: Apache-2.0
"""Opt-in W3C JSON-LD exporter aligned with ISO 21597 ICDD & ICDDL (Höltgen et al., 2021; Hagedorn, 2023)."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from cde_json.models import ProjectSpine

_TYPE_PREFIX = {
    "Container": "doc",
    "Revision": "rev",
    "BcfIssue": "bcf",
    "IfcElement": "ifc",
}


def _iri(base: str, entity_type: str, raw_id: str) -> str:
    segment = _TYPE_PREFIX.get(entity_type, "artifact")
    encoded = quote(str(raw_id), safe="-._~:@/")
    return f"{base}{segment}:{encoded}"


def export_jsonld_icdd(spine: ProjectSpine) -> dict[str, Any]:
    """Project Canonical cde.project/1 into W3C JSON-LD using ISO 21597 ct/ls/els & icddl namespaces."""
    proj_enc = quote(spine.project_id, safe="-._~")
    base = f"urn:haparchida:cde:{proj_enc}:"
    graph: list[dict[str, Any]] = [
        {
            "@id": f"{base}container_description",
            "@type": "ct:ContainerDescription",
            "ct:description": spine.project_name,
            "ct:versionID": "1",
            "cde:projectId": spine.project_id,
            "cde:lifecycleFramework": spine.lifecycle_framework,
            "ct:containsDocument": [{"@id": _iri(base, "Container", c.container_id)} for c in spine.containers],
        }
    ]

    for c in spine.containers:
        graph.append(
            {
                "@id": _iri(base, "Container", c.container_id),
                "@type": "ct:InternalDocument",
                "ct:name": c.title or c.container_id,
                "ct:versionID": c.current_revision,
                "cde:iso19650Status": c.current_status,
                "cde:suitability": c.current_suitability,
                "cde:discipline": c.discipline,
                "cde:phase": c.current_phase,
                "cde:sha256": c.current_sha256,
            }
        )

    for idx, link in enumerate(spine.semantic_links, start=1):
        graph.append(
            {
                "@id": f"{base}link:{idx}",
                "@type": "ls:BinaryLink",
                "cde:relation": link.relation,
                "ls:hasLinkElement": [
                    {"@type": "ls:LinkElement", "ls:hasDocument": {"@id": _iri(base, link.source_type, link.source_id)}},
                    {"@type": "ls:LinkElement", "ls:hasDocument": {"@id": _iri(base, link.target_type, link.target_id)}},
                ],
                "icddl:provenance": link.provenance,
            }
        )

    return {
        "@context": {
            "ct": "https://standards.iso.org/iso/21597/-1/ed-1/en/Container#",
            "ls": "https://standards.iso.org/iso/21597/-1/ed-1/en/Linkset#",
            "els": "https://standards.iso.org/iso/21597/-2/ed-1/en/ExtendedLinkset#",
            "icddl": "https://w3id.org/icddl#",
            "cde": "https://github.com/sw-83/haparchida-cde-json/ns/cde#",
        },
        "@graph": graph,
    }

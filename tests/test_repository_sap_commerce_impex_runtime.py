from __future__ import annotations

from pathlib import Path

from agentsorch.knowledge.projection import ProjectionV3Compiler
from agentsorch.knowledge.repository.index_operations import prepare_repository_index_runtime
from agentsorch.knowledge.repository.sap_commerce_impex_pack import (
    SapCommerceImpexSourceInterpreter,
    sap_commerce_impex_evidence_from_document,
)
from agentsorch.knowledge.repository.sap_commerce_pack import (
    SAP_COMMERCE_DEFAULT_MAX_FILES,
    SAP_COMMERCE_DEFAULT_MAX_TOTAL_BYTES,
)
from agentsorch.knowledge.repository.semantic_indexing import (
    SemanticDocumentRepositoryIndexer,
)


def _activate_sap(workspace: Path) -> None:
    config = workspace / "hybris" / "config"
    config.mkdir(parents=True, exist_ok=True)
    (config / "cloudextensions.xml").write_text(
        '<hybrisconfig><extensions><extension name="customcore" /></extensions></hybrisconfig>',
        encoding="utf-8",
    )


def test_default_sap_runtime_admits_impex_with_bounded_pack_defaults(tmp_path: Path) -> None:
    _activate_sap(tmp_path)

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-impex-defaults",
    )

    assert isinstance(runtime.indexer, SemanticDocumentRepositoryIndexer)
    assert "*.impex" in runtime.indexer.config.include_patterns
    assert runtime.indexer.config.max_files >= SAP_COMMERCE_DEFAULT_MAX_FILES
    assert runtime.indexer.config.max_total_bytes >= SAP_COMMERCE_DEFAULT_MAX_TOTAL_BYTES
    assert [item.indexing_contract_id for item in runtime.indexer.source_interpreters] == [
        "sap.commerce.impex-source"
    ]
    assert [
        item.indexing_contract_version for item in runtime.indexer.source_interpreters
    ] == ["2"]
    assert SapCommerceImpexSourceInterpreter().indexing_contract_version == "1"


def test_impex_runtime_indexes_only_sanitized_headers_and_projects_observed_relations(
    tmp_path: Path,
) -> None:
    _activate_sap(tmp_path)
    impex = tmp_path / "hybris" / "bin" / "custom" / "catalog" / "resources" / "catalog.impex"
    impex.parent.mkdir(parents=True)
    impex.write_text(
        """$catalogVersion=catalogVersion(catalog(id[default=SECRET_CATALOG]),version[default='Online'])[unique=true]
INSERT_UPDATE Product; code[unique=true]; $catalogVersion; media[translator=de.hybris.platform.impex.jalo.media.MediaDataTranslator]; password[default=SECRET_DEFAULT]
; p1 ; secret-catalog ; SECRET_DATA_ROW ; SECRET_DATA_ROW
UPDATE GenericItem[processor=de.hybris.platform.commerceservices.impex.impl.ConfigPropertyImportProcessor]; pk[unique=true]
; 8796093054977
""",
        encoding="utf-8",
    )

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-impex",
    )
    result = runtime.indexer.index(tmp_path)
    documents = [item for item in result.documents if item.path.endswith("catalog.impex")]

    assert len(documents) == 2
    rendered = "\n".join(item.content for item in documents)
    for secret in (
        "SECRET_CATALOG",
        "SECRET_DEFAULT",
        "SECRET_DATA_ROW",
        "8796093054977",
    ):
        assert secret not in rendered

    first = next(
        item
        for item in documents
        if (sap_commerce_impex_evidence_from_document(item) is not None)
        and sap_commerce_impex_evidence_from_document(item).evidence.item_type == "Product"
    )
    first_evidence = sap_commerce_impex_evidence_from_document(first)
    assert first_evidence is not None
    assert first_evidence.evidence.operation == "INSERT_UPDATE"
    assert first_evidence.evidence.item_type == "Product"
    assert first_evidence.line_start == first.line_start == first.line_end
    assert not any(key.startswith("sap_commerce") for key in first.metadata)

    first_projection = ProjectionV3Compiler().compile(first).to_mapping()
    assert "targets_type" in first_projection["relation_types"]
    assert "uses_translator" in first_projection["relation_types"]
    assert "product" in first_projection["relation_targets"]
    assert (
        "de.hybris.platform.impex.jalo.media.mediadatatranslator"
        in first_projection["relation_targets"]
    )
    assert "targets_type:product" in first_projection["relation_tokens"]

    second = next(
        item
        for item in documents
        if (sap_commerce_impex_evidence_from_document(item) is not None)
        and sap_commerce_impex_evidence_from_document(item).evidence.item_type == "GenericItem"
    )
    second_projection = ProjectionV3Compiler().compile(second).to_mapping()
    assert "uses_processor" in second_projection["relation_types"]
    assert (
        "de.hybris.platform.commerceservices.impex.impl.configpropertyimportprocessor"
        in second_projection["relation_targets"]
    )


def test_impex_without_supported_headers_never_falls_back_to_raw_text(tmp_path: Path) -> None:
    _activate_sap(tmp_path)
    data = tmp_path / "hybris" / "bin" / "custom" / "catalog" / "resources" / "data.impex"
    data.parent.mkdir(parents=True)
    data.write_text("; SECRET_ONLY_DATA ; must-not-index\n", encoding="utf-8")

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-impex-empty",
    )
    result = runtime.indexer.index(tmp_path)

    assert not any(item.path.endswith("data.impex") for item in result.documents)
    assert "SECRET_ONLY_DATA" not in "\n".join(item.content for item in result.documents)


def test_explicit_policy_controls_impex_admission_and_limits(tmp_path: Path) -> None:
    _activate_sap(tmp_path)
    policy_dir = tmp_path / ".agentsorch"
    policy_dir.mkdir()
    (policy_dir / "indexing.yaml").write_text(
        """version: 1
selection:
  replace_default_includes: true
  include:
    - "*.xml"
limits:
  max_files: 23
  max_total_bytes: 45678
""",
        encoding="utf-8",
    )

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-impex-policy",
    )

    assert runtime.indexer.config.include_patterns == ("*.xml",)
    assert runtime.indexer.config.max_files == 23
    assert runtime.indexer.config.max_total_bytes == 45678
    assert "*.impex" not in runtime.indexer.config.include_patterns

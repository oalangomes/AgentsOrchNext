from pathlib import Path

import pytest

from agentsorch.knowledge.projection import ProjectionV3Compiler
from agentsorch.knowledge.repository.index_operations import prepare_repository_index_runtime
from agentsorch.knowledge.repository.sap_commerce_java_pack import (
    SapCommerceJavaExtensionPointCodec,
    sap_commerce_java_extension_point_evidence_from_document,
)


def _write_java(root: Path, relative: str, content: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _documents(tmp_path: Path):
    java_root = tmp_path / "hybris" / "bin" / "custom" / "acme" / "src"
    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/commerce",
        branch="main",
        revision="rev-s8",
    )
    return java_root, runtime, runtime.indexer.index(tmp_path).documents


def _by_symbol(documents):
    return {
        document.evidence.symbol.name: document
        for document in documents
        if document.evidence.symbol is not None
    }


def test_direct_sap_contracts_preserve_generic_arguments_and_emit_relations(tmp_path: Path) -> None:
    java_root, _, documents = _documents(tmp_path)
    _write_java(
        java_root,
        "com/acme/CommerceExtensions.java",
        """package com.acme;
import de.hybris.platform.converters.Populator;
import de.hybris.platform.servicelayer.dto.converter.Converter;
import de.hybris.platform.servicelayer.interceptor.ValidateInterceptor;
import de.hybris.platform.servicelayer.interceptor.PrepareInterceptor;
import de.hybris.platform.servicelayer.interceptor.InitDefaultsInterceptor;
import de.hybris.platform.servicelayer.interceptor.RemoveInterceptor;
import de.hybris.platform.servicelayer.interceptor.LoadInterceptor;
import de.hybris.platform.servicelayer.event.impl.AbstractEventListener;
class ProductPopulator implements Populator<Map<String, List<ProductModel>>, ProductData> {}
class ProductConverter implements Converter<ProductModel, ProductData> {}
class ProductValidate implements ValidateInterceptor<ProductModel> {}
class ProductPrepare implements PrepareInterceptor<ProductModel> {}
class ProductDefaults implements InitDefaultsInterceptor<ProductModel> {}
class ProductRemove implements RemoveInterceptor<ProductModel> {}
class ProductLoad implements LoadInterceptor<ProductModel> {}
class ProductEvents extends AbstractEventListener<ProductEvent> {}
""",
    )
    _, runtime, documents = _documents(tmp_path)
    by_name = _by_symbol(documents)

    expected = {
        "ProductPopulator": ("populator", ("Map<String, List<ProductModel>>", "ProductData")),
        "ProductConverter": ("converter", ("ProductModel", "ProductData")),
        "ProductValidate": ("validate-interceptor", ("ProductModel",)),
        "ProductPrepare": ("prepare-interceptor", ("ProductModel",)),
        "ProductDefaults": ("init-defaults-interceptor", ("ProductModel",)),
        "ProductRemove": ("remove-interceptor", ("ProductModel",)),
        "ProductLoad": ("load-interceptor", ("ProductModel",)),
        "ProductEvents": ("event-listener", ("ProductEvent",)),
    }
    assert "sap.commerce.java-extension-point" in [
        item.indexing_contract_id for item in runtime.indexer.semantic_enrichers
    ]
    for name, (role, arguments) in expected.items():
        units = sap_commerce_java_extension_point_evidence_from_document(by_name[name])
        assert units is not None
        assert len(units) == 1
        assert units[0].evidence.role == role
        assert units[0].evidence.type_arguments == arguments

    relations = by_name["ProductPopulator"].evidence.relations.semantic
    assert {(item.kind, item.target) for item in relations} >= {
        ("populates_from", "Map<String, List<ProductModel>>"),
        ("populates_to", "ProductData"),
    }
    assert {(item.kind, item.target) for item in by_name["ProductConverter"].evidence.relations.semantic} >= {
        ("converts_from", "ProductModel"),
        ("converts_to", "ProductData"),
    }
    assert ("intercepts_type", "ProductModel") in {
        (item.kind, item.target) for item in by_name["ProductValidate"].evidence.relations.semantic
    }
    assert ("listens_to", "ProductEvent") in {
        (item.kind, item.target) for item in by_name["ProductEvents"].evidence.relations.semantic
    }


def test_multiple_direct_contracts_and_canonical_wildcard_import_are_all_promoted(
    tmp_path: Path,
) -> None:
    java_root, _, _ = _documents(tmp_path)
    _write_java(
        java_root,
        "com/acme/MultiExtension.java",
        """package com.acme;
import de.hybris.platform.converters.*;
class MultiExtension extends BaseExtension implements Populator<ProductModel, ProductData>, Populator<Source, Target> {}
""",
    )
    _, _, documents = _documents(tmp_path)
    document = _by_symbol(documents)["MultiExtension"]
    units = sap_commerce_java_extension_point_evidence_from_document(document)
    assert units is not None
    assert [unit.evidence.type_arguments for unit in units] == [
        ("ProductModel", "ProductData"),
        ("Source", "Target"),
    ]


def test_only_exact_imports_or_fqcn_promote_sap_contracts(tmp_path: Path) -> None:
    java_root, _, _ = _documents(tmp_path)
    _write_java(
        java_root,
        "com/acme/FalseSignals.java",
        """package com.acme;
import org.springframework.core.convert.converter.Converter;
import org.zkoss.zk.ui.event.EventListener;
class NamedPopulator {}
class SpringConverter implements Converter<ProductModel, ProductData> {}
class ZkListener implements EventListener<Event> {}
class WrongInterceptor implements com.acme.ValidateInterceptor<ProductModel> {}
""",
    )
    _, _, documents = _documents(tmp_path)
    by_name = _by_symbol(documents)
    assert all(
        sap_commerce_java_extension_point_evidence_from_document(by_name[name]) is None
        for name in ("NamedPopulator", "SpringConverter", "ZkListener", "WrongInterceptor")
    )


def test_malformed_generic_and_non_direct_inheritance_fail_closed(tmp_path: Path) -> None:
    java_root, _, _ = _documents(tmp_path)
    _write_java(
        java_root,
        "com/acme/Malformed.java",
        """package com.acme;
import de.hybris.platform.converters.Populator;
class Malformed implements Populator<Map<String, List<ProductModel>> {}
class IndirectPopulator extends BasePopulator {}
""",
    )
    _, _, documents = _documents(tmp_path)
    by_name = _by_symbol(documents)
    assert sap_commerce_java_extension_point_evidence_from_document(by_name["Malformed"]) is None
    assert sap_commerce_java_extension_point_evidence_from_document(by_name["IndirectPopulator"]) is None


def test_extension_evidence_is_owned_by_one_java_symbol_chunk_and_projection_stays_v3(
    tmp_path: Path,
) -> None:
    java_root, _, _ = _documents(tmp_path)
    _write_java(
        java_root,
        "com/acme/ChunkedPopulator.java",
        """package com.acme;
import de.hybris.platform.converters.Populator;
class ChunkedPopulator implements Populator<ProductModel, ProductData> {
    String one() { return "one"; }
    String two() { return "two"; }
    String three() { return "three"; }
}
""",
    )
    _, _, documents = _documents(tmp_path)
    matching = [document for document in documents if document.evidence.symbol and document.evidence.symbol.name == "ChunkedPopulator"]
    assert len(matching) == 1
    assert len(sap_commerce_java_extension_point_evidence_from_document(matching[0]) or ()) == 1
    projection = ProjectionV3Compiler().compile(matching[0]).to_mapping()
    assert projection["projection_version"] == "3"
    assert "semantic_kind:sap.commerce:java-extension-point" in projection["structural_tokens"]
    assert not any(key.startswith("sap_") for key in projection)


def test_extension_codec_is_strict_and_versioned() -> None:
    codec = SapCommerceJavaExtensionPointCodec()
    with pytest.raises(ValueError):
        codec.from_payload({"units": [{"evidence": {}, "line_start": 1, "line_end": 2}]})
    with pytest.raises(ValueError):
        codec.from_payload({"units": [], "extra": True})

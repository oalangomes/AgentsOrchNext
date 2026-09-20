from pathlib import Path

import pytest

from agentsorch.knowledge.projection import ProjectionV3Compiler
from agentsorch.knowledge.repository.index_operations import prepare_repository_index_runtime
from agentsorch.knowledge.repository.sap_commerce_java import (
    SapCommerceJavaExtensionPointEvidence,
    SapCommerceJavaExtensionPointUnit,
)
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
class RawPopulator implements Populator {}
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
        "RawPopulator": ("populator", ()),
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
        (
            "implements_contract",
            "de.hybris.platform.converters.Populator",
        ),
        ("populates_from", "Map<String, List<ProductModel>>"),
        ("populates_to", "ProductData"),
    }
    assert all(
        (item.resolution, item.evidence_basis) == ("observed", "source")
        for item in relations
        if item.kind == "implements_contract"
    )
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
    event_relations = by_name["ProductEvents"].evidence.relations.semantic
    assert (
        "extends_contract",
        "de.hybris.platform.servicelayer.event.impl.AbstractEventListener",
    ) in {(item.kind, item.target) for item in event_relations}
    assert all(
        (item.resolution, item.evidence_basis) == ("observed", "source")
        for item in event_relations
        if item.kind == "extends_contract"
    )


def test_multiple_direct_contracts_and_canonical_wildcard_import_are_all_promoted(
    tmp_path: Path,
) -> None:
    java_root, _, _ = _documents(tmp_path)
    _write_java(
        java_root,
        "com/acme/MultiExtension.java",
        """package com.acme;
import de.hybris.platform.converters.*;
import de.hybris.platform.servicelayer.interceptor.ValidateInterceptor;
class MultiExtension implements Populator<ProductModel, ProductData>, ValidateInterceptor<ProductModel> {}
""",
    )
    _, _, documents = _documents(tmp_path)
    document = _by_symbol(documents)["MultiExtension"]
    units = sap_commerce_java_extension_point_evidence_from_document(document)
    assert units is not None
    assert [(unit.evidence.role, unit.evidence.type_arguments) for unit in units] == [
        ("populator", ("ProductModel", "ProductData")),
        ("validate-interceptor", ("ProductModel",)),
    ]


def test_type_parameter_bounds_do_not_mask_direct_populator_declaration(
    tmp_path: Path,
) -> None:
    java_root, _, _ = _documents(tmp_path)
    _write_java(
        java_root,
        "com/claro/facades/converters/populators/DddPopulator.java",
        """package com.claro.facades.converters.populators;
import de.hybris.platform.converters.Populator;
import de.hybris.platform.servicelayer.interceptor.ValidateInterceptor;
public class DddPopulator<
    SOURCE extends DddModel,
    TARGET extends DddData
> implements Populator<SOURCE, TARGET> {}
class ComparableBoundInterceptor<T extends Comparable<T>>
    implements ValidateInterceptor<T> {}
""",
    )

    _, _, documents = _documents(tmp_path)
    units = sap_commerce_java_extension_point_evidence_from_document(
        _by_symbol(documents)["DddPopulator"]
    )

    assert units is not None
    assert len(units) == 1
    assert units[0].evidence.declaration == "implements"
    assert units[0].evidence.type_arguments == ("SOURCE", "TARGET")
    nested_bound_units = sap_commerce_java_extension_point_evidence_from_document(
        _by_symbol(documents)["ComparableBoundInterceptor"]
    )
    assert nested_bound_units is not None
    assert nested_bound_units[0].evidence.type_arguments == ("T",)


def test_interface_directly_extending_populator_is_promoted(tmp_path: Path) -> None:
    java_root, _, _ = _documents(tmp_path)
    _write_java(
        java_root,
        "com/acme/GenericPopulator.java",
        """package com.acme;
import de.hybris.platform.converters.Populator;
public interface GenericPopulator<SOURCE, TARGET>
    extends Populator<SOURCE, TARGET> {}
""",
    )

    _, _, documents = _documents(tmp_path)
    document = _by_symbol(documents)["GenericPopulator"]
    units = sap_commerce_java_extension_point_evidence_from_document(document)

    assert units is not None
    assert len(units) == 1
    assert units[0].evidence.declaration == "extends"
    assert units[0].evidence.type_arguments == ("SOURCE", "TARGET")
    assert (
        "extends_contract",
        "de.hybris.platform.converters.Populator",
    ) in {
        (item.kind, item.target)
        for item in document.evidence.relations.semantic
    }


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
import de.hybris.platform.servicelayer.event.impl.AbstractEventListener;
class Malformed implements Populator<Map<String, List<ProductModel>> {}
class IndirectPopulator extends BasePopulator {}
class WrongArity implements Populator<ProductModel> {}
class WrongEventDeclaration implements AbstractEventListener<Event> {}
""",
    )
    _, _, documents = _documents(tmp_path)
    by_name = _by_symbol(documents)
    assert sap_commerce_java_extension_point_evidence_from_document(by_name["Malformed"]) is None
    assert sap_commerce_java_extension_point_evidence_from_document(by_name["IndirectPopulator"]) is None
    assert sap_commerce_java_extension_point_evidence_from_document(by_name["WrongArity"]) is None
    assert (
        sap_commerce_java_extension_point_evidence_from_document(
            by_name["WrongEventDeclaration"]
        )
        is None
    )


def test_extension_evidence_is_owned_by_one_java_symbol_chunk_and_projection_stays_v3(
    tmp_path: Path,
) -> None:
    policy = tmp_path / ".agentsorch"
    policy.mkdir()
    (policy / "indexing.yaml").write_text(
        """version: 1
chunking:
  max_lines: 8
  overlap_lines: 2
""",
        encoding="utf-8",
    )
    java_root = tmp_path / "hybris" / "bin" / "custom" / "acme" / "src"
    methods = "\n".join(
        f'''    String method{index}() {{
        return "{index}";
    }}'''
        for index in range(20)
    )
    _write_java(
        java_root,
        "com/acme/ChunkedPopulator.java",
        f"""package com.acme;
import de.hybris.platform.converters.Populator;
class ChunkedPopulator implements Populator<ProductModel, ProductData> {{
{methods}
}}
""",
    )
    _, _, documents = _documents(tmp_path)
    matching = [document for document in documents if document.evidence.symbol and document.evidence.symbol.name == "ChunkedPopulator"]
    assert len(matching) > 1
    owners = [
        document
        for document in matching
        if sap_commerce_java_extension_point_evidence_from_document(document) is not None
    ]
    assert len(owners) == 1
    assert len(sap_commerce_java_extension_point_evidence_from_document(owners[0]) or ()) == 1
    projection = ProjectionV3Compiler().compile(owners[0]).to_mapping()
    assert projection["projection_version"] == "3"
    assert "semantic_kind:sap.commerce:java-extension-point" in projection["structural_tokens"]
    assert not any(key.startswith("sap_") for key in projection)


def test_extension_codec_is_strict_and_versioned() -> None:
    codec = SapCommerceJavaExtensionPointCodec()
    with pytest.raises(ValueError):
        codec.from_payload({"units": [{"evidence": {}, "line_start": 1, "line_end": 2}]})
    with pytest.raises(ValueError):
        codec.from_payload({"units": [], "extra": True})


def test_extension_codec_validates_contract_declaration_and_arity() -> None:
    codec = SapCommerceJavaExtensionPointCodec()

    def unit(
        *,
        role: str,
        contract: str,
        declaration: str,
        arguments: tuple[str, ...],
    ) -> SapCommerceJavaExtensionPointUnit:
        return SapCommerceJavaExtensionPointUnit(
            evidence=SapCommerceJavaExtensionPointEvidence(
                symbol="com.acme.Extension",
                role=role,
                contract=contract,
                declaration=declaration,
                type_arguments=arguments,
            ),
            line_start=3,
            line_end=8,
        )

    populator = "de.hybris.platform.converters.Populator"
    event_listener = (
        "de.hybris.platform.servicelayer.event.impl.AbstractEventListener"
    )
    raw = unit(
        role="populator",
        contract=populator,
        declaration="implements",
        arguments=(),
    )
    assert codec.from_payload(codec.to_payload((raw,))) == (raw,)

    for arguments in (("ProductModel",), ("A", "B", "C")):
        with pytest.raises(ValueError, match="invalid contract shape"):
            codec.to_payload(
                (
                    unit(
                        role="populator",
                        contract=populator,
                        declaration="implements",
                        arguments=arguments,
                    ),
                )
            )

    with pytest.raises(ValueError, match="invalid contract shape"):
        codec.to_payload(
            (
                unit(
                    role="event-listener",
                    contract=event_listener,
                    declaration="implements",
                    arguments=("Event",),
                ),
            )
        )

from __future__ import annotations

from pathlib import Path

from benchmarks.sap_commerce_s8.calibrate import (
    OracleObservation,
    _build_indexer,
    classify_conformance,
    emitted_observations,
    indirect_candidate_diagnostics,
    oracle_observations,
    raw_declarations,
)
from agentsorch.knowledge.repository.safe_scan import SafeSource


def _source(relative: str, content: str) -> SafeSource:
    payload = content.encode("utf-8")
    return SafeSource(
        path=Path("/tmp") / Path(relative).name,
        relative=relative,
        content=content,
        size_bytes=len(payload),
        checksum="sha256:test",
    )


def _write(root: Path, relative: str, content: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def test_s8_oracle_handles_generic_bounds_interfaces_and_exact_contracts() -> None:
    source = _source(
        "hybris/bin/custom/acme/src/sample/Extensions.java",
        """package sample;
import de.hybris.platform.converters.Populator;
import de.hybris.platform.servicelayer.interceptor.ValidateInterceptor;
import de.hybris.platform.servicelayer.event.impl.AbstractEventListener;
import org.springframework.core.convert.converter.Converter;

@SuppressWarnings("unused")
public class DddPopulator<SOURCE extends DddModel, TARGET extends DddData>
    implements Populator<SOURCE, TARGET> {}

interface GenericPopulator<S, T> extends Populator<S, T> {}

class Nested implements Populator<Map<String, List<ProductModel>>, ProductData>,
    ValidateInterceptor<ProductModel> {}

class Events extends AbstractEventListener<ProductEvent> {}

class SpringConverter implements Converter<ProductModel, ProductData> {}
""",
    )

    observed = oracle_observations(source)
    by_symbol = {}
    for item in observed:
        by_symbol.setdefault(item.symbol, []).append(item)

    assert by_symbol["sample.DddPopulator"][0] == OracleObservation(
        source=source.relative,
        line=7,
        symbol="sample.DddPopulator",
        role="populator",
        contract="de.hybris.platform.converters.Populator",
        declaration="implements",
        type_arguments=("SOURCE", "TARGET"),
    )
    assert by_symbol["sample.GenericPopulator"][0].declaration == "extends"
    assert by_symbol["sample.GenericPopulator"][0].type_arguments == ("S", "T")
    assert {
        (item.role, item.type_arguments)
        for item in by_symbol["sample.Nested"]
    } == {
        ("populator", ("Map<String, List<ProductModel>>", "ProductData")),
        ("validate-interceptor", ("ProductModel",)),
    }
    assert by_symbol["sample.Events"][0].role == "event-listener"
    assert "sample.SpringConverter" not in by_symbol


def test_s8_oracle_and_product_match_on_same_source(tmp_path: Path) -> None:
    relative = "hybris/bin/custom/acme/src/sample/ProductPopulator.java"
    content = """package sample;
import de.hybris.platform.converters.Populator;

@SuppressWarnings("unused")
public class ProductPopulator<T extends ProductModel>
    implements Populator<T, ProductData> {}
"""
    _write(tmp_path, relative, content)
    source = _source(relative, content)

    result = _build_indexer(
        scope="project-owned",
        repository="example/sap",
        revision="rev-s8",
        max_files=100,
        max_file_bytes=1_000_000,
        max_total_bytes=10_000_000,
    ).index(tmp_path)

    conformance = classify_conformance(
        expected=oracle_observations(source),
        emitted=emitted_observations(result.documents),
    )

    assert conformance["summary"] == {
        "expected_units": 1,
        "emitted_units": 1,
        "missing_units": 0,
        "unexpected_units": 0,
        "mismatches": 0,
    }
    assert conformance["roles"] == {
        "populator": {"expected": 1, "emitted": 1},
    }


def test_s8_indirect_inheritance_is_diagnostic_only() -> None:
    source = _source(
        "hybris/bin/custom/acme/src/sample/Listeners.java",
        """package sample;
import de.hybris.platform.servicelayer.event.impl.AbstractEventListener;

abstract class AcmeAbstractListener<T> extends AbstractEventListener<T> {}
class OrderListener extends AcmeAbstractListener<OrderEvent> {}
""",
    )
    declarations = raw_declarations(source)
    direct = oracle_observations(source)

    diagnostics = indirect_candidate_diagnostics(declarations)

    assert len(direct) == 1
    assert diagnostics == {
        "one_hop_candidates": 1,
        "roles": {"event-listener": 1},
    }
    assert (
        classify_conformance(expected=direct, emitted=direct)["summary"]["mismatches"]
        == 0
    )


def test_s8_indirect_diagnostics_keep_duplicate_authority_trees_separate() -> None:
    body = """package sample;
import de.hybris.platform.servicelayer.event.impl.AbstractEventListener;

abstract class AcmeAbstractListener<T> extends AbstractEventListener<T> {}
class OrderListener extends AcmeAbstractListener<OrderEvent> {}
"""
    hybris = _source(
        "hybris/bin/custom/acme/src/sample/Listeners.java",
        body,
    )
    customized = _source(
        "core-customize/hybris/bin/custom/acme/src/sample/Listeners.java",
        body,
    )

    declarations = (*raw_declarations(hybris), *raw_declarations(customized))

    assert indirect_candidate_diagnostics(declarations) == {
        "one_hop_candidates": 2,
        "roles": {"event-listener": 2},
    }


def test_s8_conformance_does_not_publish_private_identities() -> None:
    expected = (
        OracleObservation(
            source="private/custom/Secret.java",
            line=17,
            symbol="private.SecretPopulator",
            role="populator",
            contract="de.hybris.platform.converters.Populator",
            declaration="implements",
            type_arguments=("SecretModel", "SecretData"),
        ),
    )
    emitted = (
        OracleObservation(
            source="other/private/Unexpected.java",
            line=20,
            symbol="private.UnexpectedListener",
            role="event-listener",
            contract=(
                "de.hybris.platform.servicelayer.event.impl."
                "AbstractEventListener"
            ),
            declaration="extends",
            type_arguments=("SecretEvent",),
        ),
    )

    payload = classify_conformance(expected=expected, emitted=emitted)

    assert payload["summary"]["mismatches"] == 2
    rendered = repr(payload)
    assert "SecretPopulator" not in rendered
    assert "SecretModel" not in rendered
    assert "UnexpectedListener" not in rendered
    assert "private/custom" not in rendered

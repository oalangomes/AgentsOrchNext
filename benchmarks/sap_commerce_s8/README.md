# SAP Commerce S8 Java extension-point calibration

This harness validates **direct S8 v1 source conformance**. It does not claim
universal SAP Commerce extension-point ground truth, runtime registration
coverage, transitive inheritance coverage, or retrieval quality.

The expected side is an independently implemented raw-Java oracle. It does not
call the production S8 parser to classify expected declarations.

## Direct v1 contract

The oracle recognizes only exact direct declarations for:

- `de.hybris.platform.converters.Populator`;
- `de.hybris.platform.servicelayer.dto.converter.Converter`;
- `ValidateInterceptor`;
- `PrepareInterceptor`;
- `InitDefaultsInterceptor`;
- `RemoveInterceptor`;
- `LoadInterceptor`;
- `AbstractEventListener`.

It preserves direct declaration kind and generic arguments and compares exact
aggregate identities:

`(source, line, symbol, role, contract, declaration, type_arguments)`.

Same-name Spring/ZK/application contracts do not qualify. Generic bounds on the
declaring type are ignored as inheritance clauses, and malformed declarations
fail closed.

## Indirect inheritance

One-hop local inheritance from a direct S8 extension point is reported under
`diagnostics.indirect_inheritance`.

For example:

```java
abstract class AcmeListener<T> extends AbstractEventListener<T> {}
class OrderListener extends AcmeListener<OrderEvent> {}
```

The second declaration is a diagnostic candidate only. It is not a v1 false
negative and does not affect `publishable`.

## Scopes

`project-owned`:

- `hybris/bin/custom/**/*.java`
- `core-customize/hybris/bin/custom/**/*.java`

`full-checkout`:

- every eligible `*.java`

Both the oracle scan and product scan must complete without truncation.

## Provenance

Unlike earlier harness defaults, S8 requires both repository identity and
expected revision explicitly on every CLI invocation.

### Corpus A — sapcomm

```bash
CORPUS="$HOME/projetos/sap comm"

git -C "$CORPUS" cat-file -e e16c79ad3179a7286b014d8dde8fe53a134caffa^{commit} &&
git -C "$CORPUS" switch --detach e16c79ad3179a7286b014d8dde8fe53a134caffa &&

python -m benchmarks.sap_commerce_s8.calibrate \
  "$CORPUS" \
  --scope both \
  --repository oalangomes/sapcomm \
  --expected-revision e16c79ad3179a7286b014d8dde8fe53a134caffa \
  --output /tmp/sap-commerce-s8-e16.json
```

### Corpus B — local hybris25

```bash
CORPUS="$HOME/projetos/hybris25"

git -C "$CORPUS" cat-file -e aad956c65bb9d1a3c2b6766f0bc47f870be68a9a^{commit} &&
git -C "$CORPUS" switch --detach aad956c65bb9d1a3c2b6766f0bc47f870be68a9a &&

python -m benchmarks.sap_commerce_s8.calibrate \
  "$CORPUS" \
  --scope both \
  --repository local/hybris25 \
  --expected-revision aad956c65bb9d1a3c2b6766f0bc47f870be68a9a \
  --output /tmp/sap-commerce-s8-hybris25.json
```

A publishable artifact requires zero missing/unexpected **direct S8 units**.
Indirect candidate counts remain diagnostic regardless of their value.

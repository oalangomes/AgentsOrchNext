from __future__ import annotations

from pathlib import Path

from benchmarks.sap_commerce_s6.calibrate import _build_indexer, classify_conformance


def _write(root: Path, name: str, body: str) -> None:
    path = root / "hybris" / "bin" / "custom" / "sample" / "src" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


def test_s6_conformance_separates_exact_markers_from_unknown_controllers(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "ApiController.java",
        """package sample;
import de.hybris.platform.commerceservices.request.mapping.annotation.ApiVersion;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;
@RestController
@ApiVersion("v2")
public class ApiController {
  @GetMapping("/api") public String api() { return "ok"; }
}
""",
    )
    _write(
        tmp_path,
        "OverrideController.java",
        """package sample;
import de.hybris.platform.commerceservices.request.mapping.annotation.RequestMappingOverride;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;
@RestController
public class OverrideController {
  @GetMapping("/override")
  @RequestMappingOverride
  public String override() { return "ok"; }
}
""",
    )
    _write(
        tmp_path,
        "DynamicController.java",
        """package sample;
import de.hybris.platform.commerceservices.request.mapping.annotation.ApiVersion;
import org.springframework.web.bind.annotation.RestController;
@RestController
@ApiVersion(ApiConstants.VERSION)
public class DynamicController {
  public String dynamic() { return "ok"; }
}
""",
    )
    _write(
        tmp_path,
        "UnknownController.java",
        """package sample;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;
@RestController
public class UnknownController {
  @GetMapping("/unknown") public String unknown() { return "ok"; }
}
""",
    )
    _write(
        tmp_path,
        "FakeController.java",
        """package sample;
import com.example.ApiVersion;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;
@RestController
@ApiVersion("v2")
public class FakeController {
  @GetMapping("/fake") public String fake() { return "ok"; }
}
""",
    )

    result = _build_indexer(
        scope="custom-only",
        repository="example/sap",
        revision="rev-s6",
        max_files=100,
        max_file_bytes=1_000_000,
        max_total_bytes=10_000_000,
    ).index(tmp_path)
    classified = classify_conformance(result.documents)
    summary = classified["summary"]

    assert summary["java_class_declarations"] == 5
    assert summary["structural_controller_candidates"] == 5
    assert summary["expected_occ_roles"] == 3
    assert summary["emitted_occ_roles"] == 3
    assert summary["unknown_structural_controllers"] == 2
    assert summary["false_positives"] == 0
    assert summary["false_negatives"] == 0
    assert summary["signal_mismatches"] == 0
    assert summary["api_version_mismatches"] == 0
    assert summary["duplicate_units"] == 0
    assert summary["mismatches"] == 0
    assert summary["api_version_literal"] == 1
    assert summary["api_version_unknown"] == 1
    assert classified["signals"] == {
        "api-version": 2,
        "request-mapping-override": 1,
        "site-channel-restriction": 0,
    }

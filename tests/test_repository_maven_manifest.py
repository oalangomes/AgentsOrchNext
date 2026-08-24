from __future__ import annotations

from pathlib import Path

from agentsorch.knowledge.repository.evidence import KnowledgeEvidence
from agentsorch.knowledge.repository.indexing import RepositoryIndexConfig, RepositoryIndexer
from agentsorch.knowledge.repository.manifest import (
    ManifestConstraintEvidence,
    ManifestCoordinateEvidence,
    ManifestDependencyEvidence,
    ManifestPluginEvidence,
    ManifestPluginExecutionEvidence,
    ManifestPropertyEvidence,
    extract_manifest_evidence,
)
from agentsorch.knowledge.repository.structure import default_structural_symbol_extractors


POM = """\
<project xmlns="http://maven.apache.org/POM/4.0.0">
  <modelVersion>4.0.0</modelVersion>
  <parent>
    <groupId>com.acme.platform</groupId>
    <artifactId>acme-parent</artifactId>
    <version>7.4.0</version>
    <relativePath>../parent</relativePath>
  </parent>
  <artifactId>orders-service</artifactId>
  <name>Orders Service</name>
  <description>Order orchestration service</description>
  <packaging>jar</packaging>
  <prerequisites>
    <maven>[3.9,4.0)</maven>
  </prerequisites>
  <properties>
    <java.version>21</java.version>
    <spring.version>6.2.1</spring.version>
  </properties>
  <modules>
    <module>orders-api</module>
    <module>orders-core</module>
  </modules>
  <dependencies>
    <dependency>
      <groupId>org.springframework</groupId>
      <artifactId>spring-context</artifactId>
      <version>${spring.version}</version>
    </dependency>
    <dependency>
      <groupId>org.junit.jupiter</groupId>
      <artifactId>junit-jupiter</artifactId>
      <version>5.11.4</version>
      <scope>test</scope>
      <optional>true</optional>
    </dependency>
  </dependencies>
  <dependencyManagement>
    <dependencies>
      <dependency>
        <groupId>org.testcontainers</groupId>
        <artifactId>testcontainers-bom</artifactId>
        <version>1.20.4</version>
        <type>pom</type>
        <scope>import</scope>
      </dependency>
    </dependencies>
  </dependencyManagement>
  <build>
    <plugins>
      <plugin>
        <groupId>org.apache.maven.plugins</groupId>
        <artifactId>maven-compiler-plugin</artifactId>
        <version>3.13.0</version>
        <extensions>false</extensions>
        <executions>
          <execution>
            <id>compile-java</id>
            <phase>compile</phase>
            <goals>
              <goal>compile</goal>
              <goal>testCompile</goal>
            </goals>
          </execution>
        </executions>
      </plugin>
    </plugins>
    <pluginManagement>
      <plugins>
        <plugin>
          <artifactId>maven-surefire-plugin</artifactId>
          <version>3.5.2</version>
          <inherited>false</inherited>
        </plugin>
      </plugins>
    </pluginManagement>
  </build>
</project>
"""


def test_pom_extracts_typed_maven_manifest_semantics_without_resolving_parent() -> None:
    manifest = extract_manifest_evidence("services/orders/pom.xml", POM)

    assert manifest is not None
    assert manifest.ecosystem == "maven"
    assert manifest.model_version == "4.0.0"
    assert manifest.group is None
    assert manifest.name == "orders-service"
    assert manifest.version is None
    assert manifest.display_name == "Orders Service"
    assert manifest.description == "Order orchestration service"
    assert manifest.packaging == "jar"
    assert manifest.parent == ManifestCoordinateEvidence(
        group="com.acme.platform",
        name="acme-parent",
        version="7.4.0",
        relative_path="../parent",
    )
    assert manifest.runtime_constraints == (
        ManifestConstraintEvidence(name="maven", requirement="[3.9,4.0)"),
    )
    assert manifest.properties == (
        ManifestPropertyEvidence(name="java.version", value="21"),
        ManifestPropertyEvidence(name="spring.version", value="6.2.1"),
    )
    assert manifest.modules == ("orders-api", "orders-core")
    assert manifest.dependencies == (
        ManifestDependencyEvidence(
            group="org.springframework",
            name="spring-context",
            requirement="${spring.version}",
            scope="compile",
        ),
        ManifestDependencyEvidence(
            group="org.junit.jupiter",
            name="junit-jupiter",
            requirement="5.11.4",
            scope="test",
            optional=True,
        ),
    )
    assert manifest.managed_dependencies == (
        ManifestDependencyEvidence(
            group="org.testcontainers",
            name="testcontainers-bom",
            requirement="1.20.4",
            scope="import",
            dependency_type="pom",
            managed=True,
        ),
    )
    assert manifest.plugins == (
        ManifestPluginEvidence(
            group="org.apache.maven.plugins",
            name="maven-compiler-plugin",
            version="3.13.0",
            extensions=False,
            executions=(
                ManifestPluginExecutionEvidence(
                    execution_id="compile-java",
                    phase="compile",
                    goals=("compile", "testCompile"),
                ),
            ),
        ),
    )
    assert manifest.managed_plugins == (
        ManifestPluginEvidence(
            name="maven-surefire-plugin",
            version="3.5.2",
            managed=True,
            inherited=False,
        ),
    )


def test_maven_manifest_mapping_round_trip_preserves_extended_fields() -> None:
    manifest = extract_manifest_evidence("pom.xml", POM)

    assert manifest is not None
    restored = KnowledgeEvidence.from_mapping(
        KnowledgeEvidence(manifest=manifest).to_mapping()
    )

    assert restored.manifest == manifest


def test_pom_fails_closed_for_invalid_root_model_or_doctype() -> None:
    assert extract_manifest_evidence("pom.xml", "<not-project />") is None
    assert (
        extract_manifest_evidence(
            "pom.xml",
            "<project><modelVersion>5.0.0</modelVersion></project>",
        )
        is None
    )
    assert (
        extract_manifest_evidence(
            "pom.xml",
            "<!DOCTYPE project><project><modelVersion>4.0.0</modelVersion></project>",
        )
        is None
    )
    assert extract_manifest_evidence("other.xml", POM) is None


def test_repository_indexer_persists_maven_manifest_on_structural_xml_chunks(
    tmp_path: Path,
) -> None:
    pom = tmp_path / "pom.xml"
    pom.write_text(POM, encoding="utf-8")

    indexer = RepositoryIndexer(
        RepositoryIndexConfig(
            repository="acme/orders",
            branch="main",
            revision="maven-manifest-regression",
        ),
        symbol_extractors=default_structural_symbol_extractors(),
    )
    result = indexer.index(tmp_path)

    documents = [item for item in result.documents if item.path == "pom.xml"]
    assert documents
    assert all(item.language == "xml" for item in documents)
    assert all(item.evidence.manifest is not None for item in documents)
    assert all(item.evidence.manifest.name == "orders-service" for item in documents)
    assert all(
        item.evidence.relations.dependencies == ("spring-context", "junit-jupiter")
        for item in documents
    )
    assert all(
        item.evidence.manifest.managed_dependencies[0].name == "testcontainers-bom"
        for item in documents
    )
    assert any(
        item.metadata["chunk_strategy"] == "xml-element"
        for item in documents
    )
    assert result.changes.removal_detection_complete is True

from __future__ import annotations

from agentsorch.knowledge.repository.manifest import extract_manifest_evidence


def test_maven_profile_dependencies_and_plugins_are_not_promoted_as_unconditional() -> None:
    pom = """\
<project xmlns="http://maven.apache.org/POM/4.0.0">
  <modelVersion>4.0.0</modelVersion>
  <groupId>com.acme</groupId>
  <artifactId>profiled-app</artifactId>
  <version>1.0.0</version>
  <dependencies>
    <dependency>
      <groupId>com.acme</groupId>
      <artifactId>always-on</artifactId>
    </dependency>
  </dependencies>
  <profiles>
    <profile>
      <id>integration</id>
      <dependencies>
        <dependency>
          <groupId>org.testcontainers</groupId>
          <artifactId>testcontainers</artifactId>
          <scope>test</scope>
        </dependency>
      </dependencies>
      <build>
        <plugins>
          <plugin>
            <artifactId>maven-failsafe-plugin</artifactId>
          </plugin>
        </plugins>
      </build>
    </profile>
  </profiles>
</project>
"""

    manifest = extract_manifest_evidence("pom.xml", pom)

    assert manifest is not None
    assert tuple(item.name for item in manifest.dependencies) == ("always-on",)
    assert manifest.plugins == ()
    assert manifest.managed_dependencies == ()
    assert manifest.managed_plugins == ()

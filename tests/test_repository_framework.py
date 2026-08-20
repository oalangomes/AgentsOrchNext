from __future__ import annotations

from agentsorch.knowledge.repository.framework import (
    BehaviorScope,
    EventEvidence,
    FrameworkEvidence,
    RouteEvidence,
    extract_framework_evidence,
)
from agentsorch.knowledge.repository.imports import ImportEvidence


def test_fastapi_literal_decorator_becomes_route_evidence() -> None:
    imports = (
        ImportEvidence(name="FastAPI", source="fastapi", kind="named", line=1),
    )
    content = (
        '@app.get("/medications/{id}")\n'
        "async def get_medication(id: str):\n"
        "    return service.get(id)\n"
    )

    evidence = extract_framework_evidence(
        "python",
        content,
        imports,
        source_symbol="api.get_medication",
        line_start=20,
    )

    assert evidence == FrameworkEvidence(
        routes=(
            RouteEvidence(
                source_symbol="api.get_medication",
                http_method="GET",
                path="/medications/{id}",
                framework="fastapi",
                mechanism="@app.get",
                line=20,
                resolution="framework_pattern",
            ),
        )
    )


def test_fastapi_dynamic_path_and_missing_framework_import_fail_closed() -> None:
    content = (
        '@app.get(prefix + "/medications")\n'
        "def list_medications():\n"
        "    return []\n"
    )
    imports = (
        ImportEvidence(name="FastAPI", source="fastapi", kind="named", line=1),
    )

    assert extract_framework_evidence(
        "python",
        content,
        imports,
        source_symbol="api.list_medications",
        line_start=1,
    ).routes == ()
    assert extract_framework_evidence(
        "python",
        '@app.get("/literal")\ndef literal():\n    return []\n',
        (),
        source_symbol="api.literal",
        line_start=1,
    ).routes == ()


def test_express_routes_support_multiline_literal_path_and_ignore_comments() -> None:
    imports = (
        ImportEvidence(name="express", source="express", kind="default", line=1),
    )
    content = (
        "// router.delete('/commented', handler);\n"
        "router.get(\n"
        "  '/occurrences',\n"
        "  authenticateUser,\n"
        "  controller.getOccurrences\n"
        ");\n"
        "router.post('/:id/usage', authenticateUser, controller.recordUsage);\n"
        "const dynamicPath = '/dynamic';\n"
        "router.get(dynamicPath, controller.dynamic);\n"
    )

    evidence = extract_framework_evidence(
        "javascript",
        content,
        imports,
        source_symbol="modules.medication.routes.index",
        line_start=40,
    )

    assert evidence.routes == (
        RouteEvidence(
            source_symbol="modules.medication.routes.index",
            http_method="GET",
            path="/occurrences",
            framework="express",
            mechanism="router.get",
            line=41,
            resolution="framework_pattern",
        ),
        RouteEvidence(
            source_symbol="modules.medication.routes.index",
            http_method="POST",
            path="/:id/usage",
            framework="express",
            mechanism="router.post",
            line=46,
            resolution="framework_pattern",
        ),
    )


def test_express_pattern_requires_typed_express_import() -> None:
    content = "router.get('/users', controller.list);\n"

    evidence = extract_framework_evidence(
        "javascript",
        content,
        (ImportEvidence.legacy("express"),),
        source_symbol="routes.users",
        line_start=1,
    )

    assert evidence == FrameworkEvidence()


def test_spring_mvc_combines_class_prefix_and_method_mapping() -> None:
    imports = (
        ImportEvidence(
            name="RequestMapping",
            source="org.springframework.web.bind.annotation.RequestMapping",
            kind="type",
            line=1,
        ),
        ImportEvidence(
            name="GetMapping",
            source="org.springframework.web.bind.annotation.GetMapping",
            kind="type",
            line=2,
        ),
    )
    content = (
        '@RequestMapping("/api/medications")\n'
        "public class MedicationController {\n"
        '  @GetMapping("/{id}")\n'
        "  public Medication get(String id) { return service.get(id); }\n"
        "}\n"
    )
    scopes = (
        BehaviorScope(
            source_symbol="com.example.MedicationController.get",
            line_start=12,
            line_end=13,
        ),
    )

    evidence = extract_framework_evidence(
        "java",
        content,
        imports,
        source_symbol="com.example.MedicationController",
        line_start=10,
        scopes=scopes,
    )

    assert evidence.routes == (
        RouteEvidence(
            source_symbol="com.example.MedicationController.get",
            http_method="GET",
            path="/api/medications/{id}",
            framework="spring-mvc",
            mechanism="@GetMapping",
            line=12,
            resolution="framework_syntax",
        ),
    )


def test_spring_request_mapping_preserves_multiple_explicit_http_methods() -> None:
    imports = (
        ImportEvidence(
            name="RequestMapping",
            source="org.springframework.web.bind.annotation.RequestMapping",
            kind="type",
            line=1,
        ),
    )
    content = (
        "public class SearchController {\n"
        '  @RequestMapping(path = "/search", method = { RequestMethod.GET, RequestMethod.POST })\n'
        "  public Object search() { return service.search(); }\n"
        "}\n"
    )
    scopes = (
        BehaviorScope(
            source_symbol="com.example.SearchController.search",
            line_start=31,
            line_end=32,
        ),
    )

    evidence = extract_framework_evidence(
        "java",
        content,
        imports,
        source_symbol="com.example.SearchController",
        line_start=30,
        scopes=scopes,
    )

    assert [route.http_method for route in evidence.routes] == ["GET", "POST"]
    assert all(route.path == "/search" for route in evidence.routes)
    assert all(
        route.source_symbol == "com.example.SearchController.search"
        for route in evidence.routes
    )


def test_spring_kafka_listener_and_typed_template_send_are_observed() -> None:
    imports = (
        ImportEvidence(
            name="KafkaListener",
            source="org.springframework.kafka.annotation.KafkaListener",
            kind="type",
            line=1,
        ),
        ImportEvidence(
            name="KafkaTemplate",
            source="org.springframework.kafka.core.KafkaTemplate",
            kind="type",
            line=2,
        ),
    )
    content = (
        "public class MedicationEvents {\n"
        "  private final KafkaTemplate<String, Object> kafkaTemplate;\n"
        '  @KafkaListener(topics = "medication.commands")\n'
        "  public void consume(Object command) { handle(command); }\n"
        "  public void publish(Object event) {\n"
        '    kafkaTemplate.send("medication.events", event);\n'
        "  }\n"
        "}\n"
    )
    scopes = (
        BehaviorScope(
            source_symbol="com.example.MedicationEvents.consume",
            line_start=52,
            line_end=53,
        ),
        BehaviorScope(
            source_symbol="com.example.MedicationEvents.publish",
            line_start=54,
            line_end=56,
        ),
    )

    evidence = extract_framework_evidence(
        "java",
        content,
        imports,
        source_symbol="com.example.MedicationEvents",
        line_start=50,
        scopes=scopes,
    )

    assert evidence.events_consumed == (
        EventEvidence(
            source_symbol="com.example.MedicationEvents.consume",
            name="medication.commands",
            direction="consumed",
            framework="spring-kafka",
            mechanism="@KafkaListener",
            line=52,
            resolution="framework_syntax",
        ),
    )
    assert evidence.events_produced == (
        EventEvidence(
            source_symbol="com.example.MedicationEvents.publish",
            name="medication.events",
            direction="produced",
            framework="spring-kafka",
            mechanism="KafkaTemplate.send",
            line=55,
            resolution="framework_syntax",
        ),
    )


def test_spring_kafka_dynamic_topics_and_untyped_receiver_fail_closed() -> None:
    imports = (
        ImportEvidence(
            name="KafkaListener",
            source="org.springframework.kafka.annotation.KafkaListener",
            kind="type",
            line=1,
        ),
        ImportEvidence(
            name="KafkaTemplate",
            source="org.springframework.kafka.core.KafkaTemplate",
            kind="type",
            line=2,
        ),
    )
    content = (
        "public class Events {\n"
        '  @KafkaListener(topics = "${events.topic}")\n'
        "  public void consume(Object event) {}\n"
        "  public void publish(Object event) {\n"
        '    publisher.send("events", event);\n'
        "  }\n"
        "}\n"
    )

    evidence = extract_framework_evidence(
        "java",
        content,
        imports,
        source_symbol="Events",
        line_start=1,
    )

    assert evidence.events_consumed == ()
    assert evidence.events_produced == ()


def test_malformed_java_annotation_scan_is_bounded_and_recovers() -> None:
    imports = (
        ImportEvidence(
            name="GetMapping",
            source="org.springframework.web.bind.annotation.GetMapping",
            kind="type",
            line=1,
        ),
    )
    filler = "\n".join(f"int value{index};" for index in range(2000))
    content = (
        "@GetMapping(\n"
        + "\n".join("stillBroken" for _ in range(10))
        + "\n"
        + filler
        + '\n@GetMapping("/healthy")\npublic Object healthy() { return null; }\n'
    )
    healthy_line = 1 + 10 + 2000 + 1
    scopes = (
        BehaviorScope(
            source_symbol="Example.healthy",
            line_start=healthy_line,
            line_end=healthy_line + 1,
        ),
    )

    evidence = extract_framework_evidence(
        "java",
        content,
        imports,
        source_symbol="Example",
        line_start=1,
        scopes=scopes,
    )

    assert evidence.routes == (
        RouteEvidence(
            source_symbol="Example.healthy",
            http_method="GET",
            path="/healthy",
            framework="spring-mvc",
            mechanism="@GetMapping",
            line=healthy_line,
            resolution="framework_syntax",
        ),
    )


def test_typed_framework_evidence_mapping_round_trip_preserves_unknowns() -> None:
    route = RouteEvidence(
        source_symbol=None,
        http_method=None,
        path="GET /legacy",
        framework=None,
        mechanism=None,
        line=None,
        resolution="legacy",
    )
    event = EventEvidence.legacy("order.created", direction="produced")

    assert RouteEvidence.from_mapping(route.to_mapping()) == route
    assert EventEvidence.from_mapping(event.to_mapping()) == event

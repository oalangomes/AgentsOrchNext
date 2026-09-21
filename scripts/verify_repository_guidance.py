from __future__ import annotations

import ast
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

REQUIRED_FILES = {
    "opencode.json": (
        "\"$schema\"",
        "\"serena\"",
        "\"graphify\"",
        "\"context7\"",
        "start-mcp-server",
        "--project-from-cwd",
        "--context=agent",
        "scripts/graphify_mcp.py",
        "https://mcp.context7.com/mcp",
    ),
    "AGENTS.md": (
        "docs/document-authority.md",
        "agentsorch-architecture-guardian",
        "AC ->",
        "Development harness isolation",
        "Do not read or invoke `.opencode/**` as task guidance",
        "Do not read or invoke `.github/agents/**`",
        "Resolve any explicit GitHub task reference",
        "scripts/local_validation.py",
        "pre-push",
    ),
    "CODEX_RULES.md": (
        "PRECHECK",
        "IMPLEMENT",
        "AUDIT",
        "AC ->",
        "Development harness isolation",
        "task resolution -> eligibility -> targeted source/test discovery -> edit -> focused validation",
        "scripts/local_validation.py",
        "GitHub Actions",
    ),
    "src/agentsorch/AGENTS.md": (
        "Lossy adapters are forbidden",
        "Demand != Run != Execution",
        "Replay",
    ),
    "tests/AGENTS.md": (
        "AC -> test(s) -> evidence/file",
        "negative assertions",
        "orphan event",
    ),
    "docs/AGENTS.md": (
        "document-authority.md",
        "exec-plans",
        "not normative product contracts",
    ),
    "docs/exec-plans/README.md": (
        "not normative product contracts",
        "active",
        "completed",
    ),
    "docs/exec-plans/TEMPLATE.md": (
        "Acceptance evidence",
        "Negative assertions",
        "Open questions",
    ),
    ".github/PULL_REQUEST_TEMPLATE.md": (
        "Acceptance evidence",
        "Negative assertions",
        "Closes #",
    ),
    ".opencode/README.md": (
        "development tooling",
        "Compatibility baseline",
        "Bounded implementation scope",
        "Contract Discovery Gate",
        ".opencode/DEV_SCOPE.md",
        ".opencode/agent/",
        ".opencode/command/",
        "ADR 0026",
        "skills/agentsorch-architecture-guardian/SKILL.md",
    ),
    ".opencode/DEV_SCOPE.md": (
        "DIRECT",
        "PRECHECKED",
        "REVIEW_ONLY",
        "Eligibility result",
        "Required eligibility report",
        "implementation executor",
        "Consume architecture; do not author it",
        "architecture-sensitive and still be PRECHECKED",
        "no material design choice remains",
        "Model capability never turns an unresolved architecture decision",
    ),
    ".opencode/agent/agentsorch-discover.md": (
        "mode: subagent",
        "tools:",
        "edit: false",
        "task: false",
        "websearch: false",
        "edit: deny",
        "external_directory: deny",
        "Contract Discovery Report",
        "Task reference resolution gate",
        "TASK_RESOLUTION_BLOCKED",
        "gh issue view",
    ),
    ".opencode/agent/agentsorch-precheck.md": (
        "mode: subagent",
        "tools:",
        "edit: false",
        "task: false",
        "websearch: false",
        "edit: deny",
        "external_directory: deny",
        "Contract Discovery Report",
        "skills/agentsorch-architecture-guardian/SKILL.md",
        "Task reference resolution gate",
        "TASK_RESOLUTION_BLOCKED",
        "gh issue view",
    ),
    ".opencode/agent/agentsorch-implement.md": (
        "mode: primary",
        "tools:",
        "edit: true",
        "task: false",
        "websearch: false",
        "external_directory: deny",
        '"git push*": deny',
        "Implementation eligibility gate",
        ".opencode/DEV_SCOPE.md",
        "REVIEW_ONLY",
        "Contract Discovery Gate",
        "Primary responsibility — implementation",
        "Consume architecture; do not author it",
        "Architecture-sensitive work is not automatically REVIEW_ONLY",
        "OpenCode harness boundary",
        "Do not read or invoke `.github/agents/**`",
        "For a `DIRECT` task with a clear target",
        "assert True",
        "skills/agentsorch-architecture-guardian/SKILL.md",
        "Task reference resolution gate",
        "TASK_RESOLUTION_BLOCKED",
        "gh issue view",
        "python scripts/local_validation.py*",
    ),
    ".opencode/agent/agentsorch-audit.md": (
        "mode: subagent",
        "tools:",
        "edit: false",
        "task: false",
        "websearch: false",
        "edit: deny",
        "external_directory: deny",
        "agentsorch-repository-navigation",
        "agentsorch-test-evidence",
        "duplicate canonical class definitions",
        "assert True",
        "skills/agentsorch-architecture-guardian/SKILL.md",
    ),
    ".opencode/agent/agentsorch-doctor.md": (
        "mode: subagent",
        "edit: false",
        "task: false",
        "websearch: false",
        "edit: deny",
        "external_directory: deny",
        "opencode mcp list",
        "Serena",
        "Graphify",
        "Context7",
        "ast-grep",
    ),
    ".opencode/command/agentsorch-discover.md": (
        "agent: agentsorch-discover",
        "$ARGUMENTS",
        "Contract Discovery Report",
    ),
    ".opencode/command/agentsorch-precheck.md": (
        "agent: agentsorch-precheck",
        "$ARGUMENTS",
        "PRECHECK",
    ),
    ".opencode/command/agentsorch-implement.md": (
        "agent: agentsorch-implement",
        "$ARGUMENTS",
        ".opencode/DEV_SCOPE.md",
        "REVIEW_ONLY",
        "Contract Discovery Gate",
        "TASK_RESOLUTION_BLOCKED",
        "implementation contract",
        "architecture-sensitive work whose semantics were already frozen upstream",
    ),
    ".opencode/command/agentsorch-audit.md": (
        "agent: agentsorch-audit",
        "$ARGUMENTS",
        "Architecture Guardian",
    ),
    ".opencode/command/agentsorch-doctor.md": (
        "agent: agentsorch-doctor",
        "OpenCode",
        "Serena",
    ),
    ".opencode/skills/agentsorch-architecture-guardian/SKILL.md": (
        "name: agentsorch-architecture-guardian",
        "../../../skills/agentsorch-architecture-guardian/SKILL.md",
        "thin bridge",
    ),
    ".opencode/skills/agentsorch-repository-navigation/SKILL.md": (
        "name: agentsorch-repository-navigation",
        "Serena",
        "Graphify",
        "ast-grep",
        "ripgrep",
    ),
    ".opencode/skills/agentsorch-test-evidence/SKILL.md": (
        "name: agentsorch-test-evidence",
        "AC -> test(s) -> evidence/file",
        "no executor/provider call",
        "no replay side effect",
        "scripts/local_validation.py pre-push",
    ),
    ".opencode/skills/agentsorch-library-docs/SKILL.md": (
        "name: agentsorch-library-docs",
        "Context7",
        "third-party",
        "not",
        "AgentsOrch",
    ),
    "scripts/graphify_mcp.py": (
        "shutil.which",
        "graphify",
        "graphify.serve",
        "graphify-out/graph.json",
    ),
    "scripts/local_validation.py": (
        "impact-aware local validation",
        "ci_test_shards",
        "pre-push",
        "full_validation_authority",
        "--durations=50",
    ),
    ".github/copilot-instructions.md": (
        "AGENTS.md",
        "CODEX_RULES.md",
        "docs/document-authority.md",
        ".github/COPILOT_DEV_SCOPE.md",
        "agentsorch-architecture-guardian",
        ".github/agents/",
        ".github/mcp.json",
        "TASK_RESOLUTION_BLOCKED",
        "primarily a coding executor",
        "implementation contract",
        "Harness isolation — mandatory",
        "Do not read or invoke `.opencode/**`",
        "DIRECT implementation path",
        "Optional tooling must not block a bounded task",
    ),
    ".github/COPILOT_DEV_SCOPE.md": (
        "DIRECT",
        "PRECHECKED",
        "REVIEW_ONLY",
        "Implementation eligibility",
        "implementation executor",
        "PRECHECKED is the normal path for architecture-sensitive implementation",
        "no material architecture decision remains",
        "Model capability never turns an unresolved architecture decision",
    ),
    ".github/agents/agentsorch-discover.agent.md": (
        "AgentsOrch Discover",
        "Do not edit files",
        "Contract Discovery Report",
        "docs/document-authority.md",
        "Task reference resolution gate",
        "TASK_RESOLUTION_BLOCKED",
        "github/issue_read",
    ),
    ".github/agents/agentsorch-precheck.agent.md": (
        "AgentsOrch Precheck",
        ".github/COPILOT_DEV_SCOPE.md",
        "skills/agentsorch-architecture-guardian/SKILL.md",
        "PRECHECK",
        "Task reference resolution gate",
        "TASK_RESOLUTION_BLOCKED",
        "github/issue_read",
    ),
    ".github/agents/agentsorch-implement.agent.md": (
        "AgentsOrch Implement",
        ".github/COPILOT_DEV_SCOPE.md",
        "Implementation eligibility",
        "REVIEW_ONLY",
        "AC -> test(s) -> evidence/file",
        "skills/agentsorch-architecture-guardian/SKILL.md",
        "Task reference resolution gate",
        "TASK_RESOLUTION_BLOCKED",
        "github/issue_read",
        "Primary responsibility — implementation",
        "Consume architecture; do not author it",
        "Architecture-sensitive work is not automatically REVIEW_ONLY",
        "GitHub Copilot CLI harness boundary",
        "Do not read or invoke `.opencode/**`",
        "Proportional discovery gate",
        "Once that evidence is sufficient, edit",
    ),
    ".github/agents/agentsorch-audit.agent.md": (
        "AgentsOrch Audit",
        "Do not edit files",
        "Architecture Guardian",
        "skills/agentsorch-architecture-guardian/SKILL.md",
    ),
    ".github/agents/agentsorch-doctor.agent.md": (
        "AgentsOrch Doctor",
        "copilot mcp list",
        "Do not edit files",
    ),
    ".github/skills/agentsorch-architecture-guardian/SKILL.md": (
        "name: agentsorch-architecture-guardian",
        "skills/agentsorch-architecture-guardian/SKILL.md",
        "thin GitHub Copilot discovery bridge",
        "development tooling",
    ),
    ".github/mcp.json": (
        "\"mcpServers\"",
        "\"serena\"",
        "\"graphify\"",
        "\"context7\"",
        "scripts/graphify_mcp.py",
        "https://mcp.context7.com/mcp",
    ),
    ".github/hooks/copilot-cli-policy.json": (
        "\"preToolUse\"",
        "copilot_pre_tool_policy.py",
    ),
    ".github/hooks/scripts/copilot_pre_tool_policy.py": (
        "permissionDecision",
        "git\\s+push",
        "gh\\s+pr\\s+merge",
        "reset\\s+--hard",
        "download-and-execute",
    ),
}

OPENCODE_AGENT_PATHS = (
    ".opencode/agent/agentsorch-discover.md",
    ".opencode/agent/agentsorch-precheck.md",
    ".opencode/agent/agentsorch-implement.md",
    ".opencode/agent/agentsorch-audit.md",
    ".opencode/agent/agentsorch-doctor.md",
)

READ_ONLY_OPENCODE_AGENTS = (
    ".opencode/agent/agentsorch-discover.md",
    ".opencode/agent/agentsorch-precheck.md",
    ".opencode/agent/agentsorch-audit.md",
    ".opencode/agent/agentsorch-doctor.md",
)

OPENCODE_COMMAND_PATHS = (
    ".opencode/command/agentsorch-discover.md",
    ".opencode/command/agentsorch-precheck.md",
    ".opencode/command/agentsorch-implement.md",
    ".opencode/command/agentsorch-audit.md",
    ".opencode/command/agentsorch-doctor.md",
)

COPILOT_AGENT_PATHS = (
    ".github/agents/agentsorch-discover.agent.md",
    ".github/agents/agentsorch-precheck.agent.md",
    ".github/agents/agentsorch-implement.agent.md",
    ".github/agents/agentsorch-audit.agent.md",
    ".github/agents/agentsorch-doctor.agent.md",
)

READ_ONLY_COPILOT_AGENTS = (
    ".github/agents/agentsorch-discover.agent.md",
    ".github/agents/agentsorch-precheck.agent.md",
    ".github/agents/agentsorch-audit.agent.md",
    ".github/agents/agentsorch-doctor.agent.md",
)

FORBIDDEN_RUNTIME_REFERENCES = (
    "skills/agentsorch-architecture-guardian",
    "docs/exec-plans",
    "CODEX_RULES.md",
    ".opencode/agent/agentsorch-",
    ".opencode/command/agentsorch-",
    ".opencode/skills/agentsorch-architecture-guardian",
    ".opencode/skills/agentsorch-repository-navigation",
    ".opencode/skills/agentsorch-test-evidence",
    ".opencode/skills/agentsorch-library-docs",
    "agentsorch-discover",
    "agentsorch-precheck",
    "agentsorch-implement",
    "agentsorch-audit",
    "agentsorch-library-docs",
    ".github/copilot-instructions.md",
    ".github/COPILOT_DEV_SCOPE.md",
    ".github/agents/agentsorch-",
    ".github/hooks/",
    ".github/mcp.json",
)

CANONICAL_CLASS_OWNERS = {
    "ExecutionContextEnvelope": "src/agentsorch/lifecycle/definitions.py",
    "CapabilityBinding": "src/agentsorch/lifecycle/definitions.py",
    "LifecycleExecutor": "src/agentsorch/lifecycle/runtime.py",
    "ExecutionResult": "src/agentsorch/contracts.py",
}


def _fail(message: str, failures: list[str]) -> None:
    failures.append(message)


def verify_required_files(failures: list[str]) -> None:
    for relative_path, markers in REQUIRED_FILES.items():
        path = ROOT / relative_path
        if not path.is_file():
            _fail(f"missing required guidance file: {relative_path}", failures)
            continue
        content = path.read_text(encoding="utf-8")
        for marker in markers:
            if marker not in content:
                _fail(f"{relative_path}: missing marker {marker!r}", failures)


def verify_opencode_project_config(failures: list[str]) -> None:
    path = ROOT / "opencode.json"
    if not path.is_file():
        return
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        _fail(f"opencode.json: invalid JSON: {exc}", failures)
        return

    for forbidden in ("model", "small_model", "provider"):
        if forbidden in config:
            _fail(
                f"opencode.json: repository development config must not pin {forbidden}",
                failures,
            )

    mcp = config.get("mcp", {})

    serena = mcp.get("serena", {})
    command = serena.get("command")
    if not isinstance(command, list):
        _fail("opencode.json: Serena MCP command must be an argv list", failures)
        return

    expected = {"serena", "start-mcp-server", "--project-from-cwd", "--context=agent"}
    if not expected.issubset(set(command)):
        _fail(
            "opencode.json: Serena MCP must use project-from-cwd with generic agent context",
            failures,
        )

    graphify = mcp.get("graphify", {})
    graphify_command = graphify.get("command")
    if graphify_command != ["python3", "scripts/graphify_mcp.py"]:
        _fail(
            "opencode.json: Graphify MCP must use the shared repository portable launcher",
            failures,
        )

    context7 = mcp.get("context7", {})
    if context7.get("type") != "remote" or context7.get("url") != "https://mcp.context7.com/mcp":
        _fail(
            "opencode.json: Context7 must use the official remote MCP endpoint",
            failures,
        )
    if "headers" in context7 or "environment" in context7:
        _fail(
            "opencode.json: Context7 credentials must not be committed in repository config",
            failures,
        )


def verify_opencode_harness(failures: list[str]) -> None:
    plural_agent_dir = ROOT / ".opencode" / "agents"
    if plural_agent_dir.exists():
        _fail(
            ".opencode/agents/ must not exist: compatibility baseline uses "
            ".opencode/agent/ for OpenCode 1.0.190 and current releases",
            failures,
        )

    plural_command_dir = ROOT / ".opencode" / "commands"
    if plural_command_dir.exists():
        _fail(
            ".opencode/commands/ must not exist: compatibility baseline uses "
            ".opencode/command/ for OpenCode 1.0.190",
            failures,
        )

    for relative_path in OPENCODE_AGENT_PATHS:
        path = ROOT / relative_path
        if not path.is_file():
            continue
        content = path.read_text(encoding="utf-8")
        for line in content.splitlines():
            if line.strip().startswith("model:"):
                _fail(
                    f"{relative_path}: repository OpenCode agent must not pin model/provider",
                    failures,
                )
        if "task: false" not in content:
            _fail(f"{relative_path}: subagent/task tool must remain disabled", failures)
        if "websearch: false" not in content:
            _fail(f"{relative_path}: web search must remain disabled", failures)
        if "external_directory: deny" not in content:
            _fail(f"{relative_path}: external directory access must remain denied", failures)

    for relative_path in OPENCODE_COMMAND_PATHS:
        path = ROOT / relative_path
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("model:"):
                _fail(
                    f"{relative_path}: repository OpenCode command must not pin model/provider",
                    failures,
                )

    for relative_path in READ_ONLY_OPENCODE_AGENTS:
        path = ROOT / relative_path
        if not path.is_file():
            continue
        content = path.read_text(encoding="utf-8")
        if "write: false" not in content or "edit: false" not in content:
            _fail(f"{relative_path}: review agent tools must remain read-only", failures)
        if "edit: deny" not in content:
            _fail(f"{relative_path}: review agent permission must deny edits", failures)

    for relative_path in (
        ".opencode/agent/agentsorch-precheck.md",
        ".opencode/agent/agentsorch-implement.md",
        ".opencode/agent/agentsorch-audit.md",
    ):
        path = ROOT / relative_path
        if not path.is_file():
            continue
        content = path.read_text(encoding="utf-8")
        if "skills/agentsorch-architecture-guardian/SKILL.md" not in content:
            _fail(
                f"{relative_path}: missing canonical Architecture Guardian fallback",
                failures,
            )

    skill_path = ROOT / ".opencode/skills/agentsorch-architecture-guardian/SKILL.md"
    if skill_path.is_file():
        content = skill_path.read_text(encoding="utf-8")
        if "AG-01" in content or "AG-20" in content:
            _fail(
                "OpenCode Architecture Guardian bridge must not duplicate invariant catalogue",
                failures,
            )



def verify_copilot_harness(failures: list[str]) -> None:
    for relative_path in COPILOT_AGENT_PATHS:
        path = ROOT / relative_path
        if not path.is_file():
            continue
        content = path.read_text(encoding="utf-8")
        for line in content.splitlines():
            stripped = line.strip()
            if stripped.startswith("model:") or stripped.startswith("models:"):
                _fail(
                    f"{relative_path}: repository Copilot agent must not pin model/provider",
                    failures,
                )
        if "disable-model-invocation: true" not in content:
            _fail(
                f"{relative_path}: Copilot project agent must require explicit invocation",
                failures,
            )

        tools_line = next(
            (line for line in content.splitlines() if line.strip().startswith("tools:")),
            "",
        )
        if "github/*" in tools_line:
            _fail(
                f"{relative_path}: Copilot agent must not enable broad GitHub MCP writes",
                failures,
            )

    for relative_path in READ_ONLY_COPILOT_AGENTS:
        path = ROOT / relative_path
        if not path.is_file():
            continue
        content = path.read_text(encoding="utf-8")
        tools_line = next(
            (line for line in content.splitlines() if line.strip().startswith("tools:")),
            "",
        )
        if "\"edit\"" in tools_line:
            _fail(f"{relative_path}: read-only Copilot agent exposes edit tool", failures)
        if "Do not edit files" not in content:
            _fail(f"{relative_path}: read-only Copilot agent lacks explicit no-edit rule", failures)

        if relative_path != ".github/agents/agentsorch-doctor.agent.md":
            for required_tool in (
                "github/issue_read",
                "github/pull_request_read",
                "github/get_file_contents",
                "github/search_code",
            ):
                if required_tool not in tools_line:
                    _fail(
                        f"{relative_path}: missing read-only GitHub tool {required_tool}",
                        failures,
                    )

    for relative_path in (
        ".github/agents/agentsorch-discover.agent.md",
        ".github/agents/agentsorch-precheck.agent.md",
    ):
        path = ROOT / relative_path
        if not path.is_file():
            continue
        tools_line = next(
            (
                line
                for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip().startswith("tools:")
            ),
            "",
        )
        if "\"execute\"" in tools_line:
            _fail(
                f"{relative_path}: discovery/precheck must remain shell-free",
                failures,
            )

    implement_path = ROOT / ".github/agents/agentsorch-implement.agent.md"
    if implement_path.is_file():
        content = implement_path.read_text(encoding="utf-8")
        if "\"edit\"" not in next(
            (line for line in content.splitlines() if line.strip().startswith("tools:")),
            "",
        ):
            _fail("Copilot IMPLEMENT agent must expose edit tool", failures)
        for required_tool in (
            "github/issue_read",
            "github/pull_request_read",
            "github/get_file_contents",
            "github/search_code",
        ):
            if required_tool not in next(
                (
                    line
                    for line in content.splitlines()
                    if line.strip().startswith("tools:")
                ),
                "",
            ):
                _fail(
                    f"Copilot IMPLEMENT agent missing read-only GitHub tool {required_tool}",
                    failures,
                )
        for marker in (
            ".github/COPILOT_DEV_SCOPE.md",
            "REVIEW_ONLY",
            "skills/agentsorch-architecture-guardian/SKILL.md",
        ):
            if marker not in content:
                _fail(
                    f"Copilot IMPLEMENT agent missing required boundary {marker!r}",
                    failures,
                )

    mcp_path = ROOT / ".github/mcp.json"
    if mcp_path.is_file():
        try:
            config = json.loads(mcp_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            _fail(f".github/mcp.json: invalid JSON: {exc}", failures)
        else:
            servers = config.get("mcpServers", {})
            if set(servers) != {"serena", "graphify", "context7"}:
                _fail(
                    ".github/mcp.json: expected Serena, Graphify and Context7 only",
                    failures,
                )
            serena = servers.get("serena", {})
            if serena.get("command") != "serena" or serena.get("args") != [
                "start-mcp-server",
                "--context=agent",
                "--project-from-cwd",
            ]:
                _fail(".github/mcp.json: invalid Serena configuration", failures)
            graphify = servers.get("graphify", {})
            if graphify.get("command") != "python3" or graphify.get("args") != [
                "scripts/graphify_mcp.py"
            ]:
                _fail(".github/mcp.json: invalid Graphify configuration", failures)
            context7 = servers.get("context7", {})
            if (
                context7.get("type") != "http"
                or context7.get("url") != "https://mcp.context7.com/mcp"
            ):
                _fail(".github/mcp.json: invalid Context7 configuration", failures)
            for name, server in servers.items():
                if "env" in server or "headers" in server:
                    _fail(
                        f".github/mcp.json: {name} must not commit credentials/environment",
                        failures,
                    )

    skill_path = ROOT / ".github/skills/agentsorch-architecture-guardian/SKILL.md"
    if skill_path.is_file():
        skill_content = skill_path.read_text(encoding="utf-8")
        if "AG-01" in skill_content or "AG-20" in skill_content:
            _fail(
                "Copilot Architecture Guardian bridge must not duplicate invariant catalogue",
                failures,
            )

    hook_config_path = ROOT / ".github/hooks/copilot-cli-policy.json"
    if hook_config_path.is_file():
        try:
            hook_config = json.loads(hook_config_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            _fail(f"Copilot hook config invalid JSON: {exc}", failures)
        else:
            pre_tool = hook_config.get("hooks", {}).get("preToolUse", [])
            if not pre_tool:
                _fail("Copilot harness must configure preToolUse policy", failures)
            elif "copilot_pre_tool_policy.py" not in json.dumps(pre_tool):
                _fail("Copilot preToolUse must invoke repository policy script", failures)


def verify_runtime_boundary(failures: list[str]) -> None:
    runtime_root = ROOT / "src" / "agentsorch"
    for path in runtime_root.rglob("*.py"):
        content = path.read_text(encoding="utf-8")
        for forbidden in FORBIDDEN_RUNTIME_REFERENCES:
            if forbidden in content:
                relative = path.relative_to(ROOT)
                _fail(
                    f"runtime imports/references development harness: "
                    f"{relative} -> {forbidden!r}",
                    failures,
                )


def verify_python_namespace_collisions(failures: list[str]) -> None:
    runtime_root = ROOT / "src" / "agentsorch"
    directories = [runtime_root, *sorted(path for path in runtime_root.rglob("*") if path.is_dir())]
    for directory in directories:
        module_names = {
            path.stem
            for path in directory.glob("*.py")
            if path.name != "__init__.py"
        }
        package_names = {
            path.name
            for path in directory.iterdir()
            if path.is_dir() and (path / "__init__.py").is_file()
        }
        for name in sorted(module_names & package_names):
            relative = directory.relative_to(ROOT)
            _fail(
                f"python namespace collision under {relative}: both {name}.py and "
                f"{name}/__init__.py exist",
                failures,
            )


def verify_canonical_class_ownership(failures: list[str]) -> None:
    runtime_root = ROOT / "src" / "agentsorch"
    found: dict[str, list[str]] = {name: [] for name in CANONICAL_CLASS_OWNERS}

    for path in runtime_root.rglob("*.py"):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except SyntaxError as exc:
            _fail(f"cannot inspect canonical ownership; syntax error in {path}: {exc}", failures)
            continue
        relative = path.relative_to(ROOT).as_posix()
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name in found:
                found[node.name].append(relative)

    for class_name, expected_owner in CANONICAL_CLASS_OWNERS.items():
        owners = sorted(set(found[class_name]))
        if expected_owner not in owners:
            _fail(
                f"canonical class {class_name} missing from expected owner {expected_owner}; "
                f"found={owners}",
                failures,
            )
        unexpected = [owner for owner in owners if owner != expected_owner]
        for owner in unexpected:
            _fail(
                f"canonical class {class_name} redefined outside {expected_owner}: {owner}",
                failures,
            )


def main() -> int:
    failures: list[str] = []
    verify_required_files(failures)
    verify_opencode_project_config(failures)
    verify_opencode_harness(failures)
    verify_copilot_harness(failures)
    verify_runtime_boundary(failures)
    verify_python_namespace_collisions(failures)
    verify_canonical_class_ownership(failures)

    if failures:
        print("Repository guidance verification failed:")
        for failure in failures:
            print(f"- {failure}")
        return 1

    print("Repository guidance verification passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

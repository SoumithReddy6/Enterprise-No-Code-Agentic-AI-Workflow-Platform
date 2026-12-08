"""Separate executable flow edges from tool and specialist dependencies."""

from .models import Workflow

TOOL_TYPES = {
    "tool_http",
    "tool_email",
    "tool_jira",
    "tool_confluence",
    "tool_github",
    "tool_python",
    "retrieve",
    "query",
}
LOOP_TYPES = ("for_each", "repeat")


def split_graph(workflow):
    from .registry import REGISTRY

    nodes = {n.id: n for n in workflow.nodes}
    errors = []
    deps = {n.id: [] for n in workflow.nodes}
    attached = set()
    specialists = {}
    flow_edges = [e for e in workflow.edges if e.kind == "flow"]
    flow_ids = {n.id for n in workflow.nodes if n.type in ("chat_input", "manual_input")}
    for edge in flow_edges:
        flow_ids.update((edge.source, edge.target))
    for edge in workflow.edges:
        if edge.kind == "store":
            errors.append(
                "This workflow used the retired VectorDB nodes. Create a named knowledge base and reconnect a Retrieve node before importing or replaying it."
            )
            continue
        if edge.source not in nodes or edge.target not in nodes:
            if edge.kind != "flow":
                errors.append(f"Edge {edge.id} references a missing node.")
            continue
        source, target = nodes[edge.source], nodes[edge.target]
        if edge.kind == "flow":
            if edge.targetHandle not in (None, "input"):
                errors.append(f"{edge.id}: flow must enter the input port.")
            continue
        from .request_contracts import is_control

        if any(is_control(REGISTRY.get(n.type)) for n in (source, target)):
            errors.append(f"{edge.id}: control nodes must be flow steps, not body/tool/specialist attachments.")
        if edge.kind == "tool":
            if source.type not in TOOL_TYPES or target.type != "agent":
                errors.append("Tool connections must run from a tool or retrieval node to an Agent.")
            if edge.sourceHandle not in (None, "output") or edge.targetHandle not in (None, "tools"):
                errors.append("Tool connections must enter the left tools port.")
            owner, dependency = target.id, source.id
        elif edge.kind == "loop":
            # A loop body is an attached callable, exactly like a tool on an agent.
            if source.type not in LOOP_TYPES:
                errors.append("Loop connections must start at a For each or Repeat node.")
            if target.type not in TOOL_TYPES and target.type != "agent":
                errors.append("A loop body must be a tool, retrieval or Agent node.")
            if target.type in LOOP_TYPES:
                errors.append("Nested loops are not supported yet.")
            if source.type == "repeat":
                # A Repeat names which attachment is the body and which is the checker.
                if edge.sourceHandle not in ("body", "check") or edge.targetHandle not in (None, "input"):
                    errors.append("Loop connections from a Repeat must leave the body or check port.")
            elif edge.sourceHandle not in (None, "body") or edge.targetHandle not in (None, "input"):
                errors.append("Loop connections must leave the body port.")
            owner, dependency = source.id, target.id
        else:
            if source.type != "agent" or target.type != "agent":
                errors.append("Specialist connections require two Agent nodes.")
            if edge.sourceHandle not in (None, "agents") or edge.targetHandle not in (None, "input"):
                errors.append("Specialist connections must start at the right agents port.")
            if target.id in specialists:
                errors.append(f"{target.id}: specialist must have exactly one parent.")
            specialists[target.id] = source.id
            owner, dependency = source.id, target.id
        if dependency in deps[owner]:
            errors.append(f"{edge.id}: duplicate resource attachment.")
        deps[owner].append(dependency)
        attached.add(dependency)
    for node in workflow.nodes:
        if node.type == "for_each":
            bodies = [e.target for e in workflow.edges if e.kind == "loop" and e.source == node.id]
            if len(bodies) != 1:
                errors.append(f"{node.id}: For each needs exactly one attached body.")
            elif not node.config.get("body"):
                errors.append(f"{node.id}: select the attached node as the loop body.")
            elif node.config["body"] != bodies[0]:
                errors.append(f"{node.id}: the configured body must match the attached node.")
        if node.type == "repeat":
            loops = [e for e in workflow.edges if e.kind == "loop" and e.source == node.id]
            bodies = [e.target for e in loops if e.sourceHandle == "body"]
            checks = [e.target for e in loops if e.sourceHandle == "check"]
            if len(bodies) != 1:
                errors.append(f"{node.id}: Repeat needs exactly one attached body.")
            elif node.config.get("body") != bodies[0]:
                errors.append(f"{node.id}: the configured body must match the attached node.")
            if len(checks) > 1 or any(c in nodes and nodes[c].type != "agent" for c in checks):
                errors.append(f"{node.id}: a Repeat has at most one checker, and it must be an Agent.")
            elif (node.config.get("check") or "") != (checks[0] if checks else ""):
                errors.append(f"{node.id}: the configured checker must match the attached node.")
        if node.type in ("retrieve", "query") and not node.config.get("knowledge_base_id"):
            errors.append(f"{node.id}: select a knowledge base.")
        if node.id in attached and node.id in flow_ids:
            errors.append(f"{node.id}: an attached callable cannot also be a flow step.")
        if node.id in attached and node.inputs:
            errors.append(f"{node.id}: attached callables receive input from their caller; clear flow bindings.")
        if node.id in attached and node.retry.attempts and node.type.startswith("tool_"):
            from .tool_service import CONFIGS, is_write

            model = CONFIGS.get(node.type)
            try:
                write = bool(model and is_write(node.type, model.model_validate(node.config)))
            except ValueError:
                write = False  # The configuration error below is the actionable message.
            if write:
                errors.append(
                    f"{node.id}: a node that writes externally cannot be retried; a repeated attempt may duplicate a completed write."
                )
        if node.id not in flow_ids:
            definition = REGISTRY.get(node.type)
            if not definition:
                errors.append(f"Unknown node type: {node.type}.")
                continue
            try:
                definition.config_model.model_validate(node.config)
            except ValueError:
                errors.append(f"{node.id}: invalid configuration. Check required settings.")
    visiting = set()
    visited = set()

    def visit(id, depth=0):
        if id in visiting:
            errors.append("Attachment cycle is not allowed.")
            return
        if id in visited:
            return
        if depth > 100:
            errors.append("Too many attachment levels.")
            return
        visiting.add(id)
        for dep in deps.get(id, []):
            visit(dep, depth + 1)
        visiting.remove(id)
        visited.add(id)

    for id in sorted(flow_ids):
        visit(id)
    for id in nodes:
        if id not in visited:
            errors.append(f"{id}: node is unconnected or unreachable from the workflow.")
    flow = workflow.model_copy(update={"nodes": [n for n in workflow.nodes if n.id in flow_ids], "edges": flow_edges})
    return flow, deps, errors

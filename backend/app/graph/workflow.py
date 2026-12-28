from __future__ import annotations

from typing import Literal

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph

from app.graph.nodes import GraphRuntimeDeps, make_nodes
from app.graph.state import TraceMedicState


def compile_tracemedic_graph(deps: GraphRuntimeDeps, checkpointer: BaseCheckpointSaver):
    """Compile the 5-stage cyclic TraceMedic StateGraph with parallel fan-out & PostgreSQL HITL."""
    nodes = make_nodes(deps)
    max_retries = deps.settings.max_patch_retries

    workflow = StateGraph(TraceMedicState)
    for name, fn in nodes.items():
        workflow.add_node(name, fn)

    # Stage 1 -> Stage 2
    workflow.add_edge(START, "intake_sanitizer")
    workflow.add_edge("intake_sanitizer", "triage_agent")

    # Stage 3: True parallel fan-out -> converge at patch_architect
    workflow.add_edge("triage_agent", "code_investigator")
    workflow.add_edge("triage_agent", "osv_auditor")
    workflow.add_edge("code_investigator", "patch_architect")
    workflow.add_edge("osv_auditor", "patch_architect")

    # Stage 4: Cyclic Patch <-> Sandbox Verifier self-correction loop
    workflow.add_edge("patch_architect", "sandbox_verifier")

    def route_after_verification(state: TraceMedicState) -> Literal["patch_architect", "policy_gate"]:
        passed = bool(state.get("last_verification_passed"))
        verif_count = len(state.get("verification_history") or [])
        if not passed and verif_count <= max_retries:
            return "patch_architect"
        return "policy_gate"

    workflow.add_conditional_edges(
        "sandbox_verifier",
        route_after_verification,
        {
            "patch_architect": "patch_architect",
            "policy_gate": "policy_gate",
        },
    )

    # Stage 5: Deterministic Policy Gate + Durable HITL interrupt / Reject & Re-plan
    def route_after_policy(state: TraceMedicState) -> Literal["patch_architect", "finalize_postmortem"]:
        hitl = state.get("hitl_decision")
        if (
            hitl is not None
            and not hitl.get("approved")
            and state.get("status") == "running"
            and (state.get("policy_decision") or {}).get("action") == "ESCALATE"
        ):
            return "patch_architect"
        return "finalize_postmortem"

    workflow.add_conditional_edges(
        "policy_gate",
        route_after_policy,
        {
            "patch_architect": "patch_architect",
            "finalize_postmortem": "finalize_postmortem",
        },
    )

    workflow.add_edge("finalize_postmortem", END)
    return workflow.compile(checkpointer=checkpointer)

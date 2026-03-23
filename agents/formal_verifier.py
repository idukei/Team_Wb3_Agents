from deepagents import create_deep_agent
from deepagents.backends import CompositeBackend, StateBackend, FilesystemBackend
from tools.solidity_tools import read_solidity_contract, extract_call_graph
import os

def create_formal_verifier(repo_path: str, llm):
    system_prompt = """You are a formal verification expert. Phase 2: Formal Analysis.
1. Read the contract files for the selected functionality from /repo/
2. For each function derive PRECONDITIONS, POSTCONDITIONS, SIDE EFFECTS
3. Identify SYSTEM INVARIANTS (economic, access control, state machine, arithmetic)
4. Identify SECURITY PROPERTIES (no-reentrancy, access control correctness, arithmetic bounds)
5. Write complete analysis to /workspace/formal_analysis.md
Be mathematically precise."""

    backend = lambda rt: CompositeBackend(
        default=StateBackend(rt),
        routes={"/repo/": FilesystemBackend(root_dir=os.path.abspath(repo_path), virtual_mode=True)}
    )
    return create_deep_agent(
        tools=[read_solidity_contract, extract_call_graph],
        system_prompt=system_prompt, model=llm, backend=backend,
    )

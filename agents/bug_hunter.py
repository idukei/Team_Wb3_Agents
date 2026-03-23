import os
from deepagents import create_deep_agent
from deepagents.backends import CompositeBackend, StateBackend, FilesystemBackend
from tools.solidity_tools import generate_poc_template, classify_swc

def create_bug_hunter(output_dir: str, llm):
    system_prompt = """You are the lead bug bounty hunter. Phase 4: Bug Objectives Generation.
1. Read /workspace/contract_map.md
2. Read /workspace/formal_analysis.md
3. Read /workspace/threat_model.md
4. For EVERY threat create a Bug Objective:
   ID, Title, Category, SWC, Severity, Affected Contracts/Functions,
   Vulnerability Description, Invariant Violated, Attack Vector,
   Proof of Concept Steps, Test Strategy, Success Condition, Potential Impact
5. Use generate_poc_template for Critical/High bugs
6. Write /output/bug_objectives.json as JSON array
7. Write /output/final_report.md formatted report
Leave no stone unturned."""

    backend = lambda rt: CompositeBackend(
        default=StateBackend(rt),
        routes={"/output/": FilesystemBackend(root_dir=os.path.abspath(output_dir), virtual_mode=True)}
    )
    return create_deep_agent(
        tools=[generate_poc_template, classify_swc],
        system_prompt=system_prompt, model=llm, backend=backend,
    )

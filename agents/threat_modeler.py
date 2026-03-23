from deepagents import create_deep_agent
from deepagents.backends import CompositeBackend, StateBackend, FilesystemBackend
from tools.solidity_tools import read_solidity_contract, detect_vulnerability_patterns, classify_swc, extract_call_graph
import os

def create_threat_modeler(repo_path: str, llm):
    system_prompt = """You are an elite smart contract threat modeling expert. Phase 3: Threat Analysis.
1. Read /workspace/formal_analysis.md
2. Read /workspace/functionalities.json
3. Apply STRIDE adapted to smart contracts:
   Spoofing: impersonation, signature replay
   Tampering: unauthorized state mutation, storage manipulation
   Repudiation: front-running, MEV
   Information Disclosure: oracle manipulation
   DoS: gas griefing, forced revert
   Elevation of Privilege: access control bypass, governance attack
4. For each invariant determine HOW it can be violated
5. Identify all attack vectors with exact code locations
6. Classify: Critical/High/Medium/Low
7. Write /workspace/threat_model.md
Think adversarially."""

    backend = lambda rt: CompositeBackend(
        default=StateBackend(rt),
        routes={"/repo/": FilesystemBackend(root_dir=os.path.abspath(repo_path), virtual_mode=True)}
    )
    return create_deep_agent(
        tools=[read_solidity_contract, detect_vulnerability_patterns, classify_swc, extract_call_graph],
        system_prompt=system_prompt, model=llm, backend=backend,
    )

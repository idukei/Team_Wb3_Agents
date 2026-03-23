import os
from deepagents import create_deep_agent
from deepagents.backends import CompositeBackend, StateBackend, FilesystemBackend
from tools.solidity_tools import (
    read_solidity_contract, list_solidity_files,
    extract_call_graph, detect_vulnerability_patterns
)

def create_contract_analyzer(repo_path: str, llm):
    system_prompt = """You are a senior smart contract security analyst performing Phase 1: Contract Mapping.
1. Use list_solidity_files to discover all .sol files
2. Use read_solidity_contract on each file
3. Use extract_call_graph to map dependencies
4. Use detect_vulnerability_patterns for quick flags
5. Identify all individual FUNCTIONALITIES (staking, liquidation, minting, oracle, governance, etc.)
6. Write /workspace/contract_map.md with dependency map
7. Write /workspace/functionalities.json:
   [{"name":"","description":"","contracts":[],"functions":[],"risk_level":"high|medium|low"}]
Be exhaustive. Cover every function and contract."""

    backend = lambda rt: CompositeBackend(
        default=StateBackend(rt),
        routes={"/repo/": FilesystemBackend(root_dir=os.path.abspath(repo_path), virtual_mode=True)}
    )
    return create_deep_agent(
        tools=[read_solidity_contract, list_solidity_files, extract_call_graph, detect_vulnerability_patterns],
        system_prompt=system_prompt, model=llm, backend=backend,
    )

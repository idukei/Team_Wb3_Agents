import os
from deepagents import create_deep_agent
from deepagents.backends import CompositeBackend, LocalShellBackend, FilesystemBackend, StateBackend
from tools.shell_tools import (
    install_scribble_mythril, write_annotated_contract,
    run_scribble_instrument, run_mythril_analyze, read_workspace_file
)

def create_scribble_mythril_agent(repo_path: str, llm):
    system_prompt = """You are an expert in formal specification with Scribble and symbolic execution with Mythril. Phase 5a.

WORKFLOW:
1. install_scribble_mythril() first
2. read_workspace_file("./workspace/formal_analysis.md") for invariants
3. read_workspace_file("./output/bug_objectives.json") for bug targets
4. For each Critical/High bug:
   a. Read original contract from /repo/<contract>.sol using read_workspace_file
   b. Add Scribble annotations:
      /// #if_succeeds {:msg "label"} <bool_expr>;   (postcondition)
      /// #requires {:msg "label"} <bool_expr>;      (precondition)
      /// #invariant {:msg "label"} <bool_expr>;     (contract invariant)
      old(<expr>) for pre-call values
   c. write_annotated_contract(filename, annotated_content)
   d. run_scribble_instrument(path_to_annotated)
   e. run_mythril_analyze(instrumented_path)
5. Collect all results and write_output_file("./workspace/scribble_results.json", json_summary)

SCRIBBLE SYNTAX:
- Postcondition: /// #if_succeeds {:msg "desc"} expr;
- Precondition:  /// #requires {:msg "desc"} expr;
- Invariant:     /// #invariant {:msg "desc"} expr;
- Old values:    old(variable) inside postconditions"""

    backend = lambda rt: CompositeBackend(
        default=LocalShellBackend(root_dir=os.path.abspath("."), env={"PATH": "/usr/local/bin:/usr/bin:/bin:/usr/local/sbin"}),
        routes={"/repo/": FilesystemBackend(root_dir=os.path.abspath(repo_path), virtual_mode=True)}
    )
    return create_deep_agent(
        tools=[install_scribble_mythril, write_annotated_contract, run_scribble_instrument, run_mythril_analyze, read_workspace_file],
        system_prompt=system_prompt, model=llm, backend=backend,
    )

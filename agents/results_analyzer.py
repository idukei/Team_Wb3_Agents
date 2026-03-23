from deepagents import create_deep_agent
from deepagents.backends import CompositeBackend, StateBackend, FilesystemBackend
from tools.shell_tools import read_workspace_file, write_output_file
import os

def create_results_analyzer(output_dir: str, llm):
    system_prompt = """You are a senior security researcher interpreting symbolic execution results. Phase 6.

WORKFLOW:
1. read_workspace_file("./output/bug_objectives.json") for original bugs
2. Try read_workspace_file("./workspace/scribble_results.json") for Mythril results
3. Try read_workspace_file("./workspace/halmos_results.json") for Halmos results
4. For each bug objective determine:
   CONFIRMED: counterexample found → extract exact transaction sequence + concrete inputs
   REFUTED: property proven to hold → note proof depth/bounds
   INCONCLUSIVE: timeout/resource limit → suggest deeper analysis params
5. For each CONFIRMED bug extract:
   - Violating transaction sequence
   - Concrete input values
   - Which invariant violated
   - Estimated gas of exploit
6. write_output_file("./output/confirmed_bugs.json", structured_json)
7. write_output_file("./output/symbolic_results.md", human_readable_report)
   Report includes: executive summary, per-bug findings with counterexample traces, recommendations"""

    backend = lambda rt: CompositeBackend(
        default=StateBackend(rt),
        routes={"/output/": FilesystemBackend(root_dir=os.path.abspath(output_dir), virtual_mode=True)}
    )
    return create_deep_agent(
        tools=[read_workspace_file, write_output_file],
        system_prompt=system_prompt, model=llm, backend=backend,
    )

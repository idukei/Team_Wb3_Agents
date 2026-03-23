import os
import json
import sys
from typing import TypedDict, List, Optional, Literal
from dotenv import load_dotenv

from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import interrupt, Command
from langchain_fireworks import ChatFireworks
from rich.console import Console
from rich.panel import Panel
import typer

load_dotenv()
console = Console()
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


class BugBountyState(TypedDict):
    repo_path: str
    user_instructions: str
    target_contracts: List[str]
    selected_functionality: Optional[str]
    contract_map: Optional[str]
    functionalities: Optional[str]
    formal_analysis: Optional[str]
    threat_model: Optional[str]
    bug_objectives: Optional[str]
    symbolic_mode: Optional[Literal["scribble", "halmos", "skip"]]
    scribble_raw_results: Optional[str]
    halmos_raw_results: Optional[str]
    symbolic_raw_results: Optional[str]
    confirmed_bugs: Optional[List[dict]]
    final_report: Optional[str]
    messages: List
    current_phase: int
    errors: List[str]


def get_llms():
    key = os.environ["FIREWORKS_API_KEY"]
    reasoning = ChatFireworks(
        model="accounts/fireworks/models/deepseek-r1",
        fireworks_api_key=key, temperature=0.1, max_tokens=16000,
    )
    fast = ChatFireworks(
        model="accounts/fireworks/models/llama-v3p3-70b-instruct",
        fireworks_api_key=key, temperature=0, max_tokens=8000,
    )
    return reasoning, fast


def orchestrator_node(state: BugBountyState) -> BugBountyState:
    console.print(Panel("[bold cyan]Phase 0: Orchestrator[/bold cyan]"))
    import re
    contracts = re.findall(r'\b\w+\.sol\b', state.get("user_instructions", ""))
    return {
        **state,
        "target_contracts": contracts,
        "current_phase": 1,
        "errors": [],
        "messages": [{"role": "system", "content": f"Session started. Repo: {state['repo_path']}"}]
    }


def contract_analyzer_node(state: BugBountyState) -> BugBountyState:
    console.print(Panel("[bold yellow]Phase 1: Contract Analysis[/bold yellow]"))
    _, fast_llm = get_llms()
    from agents.contract_analyzer import create_contract_analyzer
    agent = create_contract_analyzer(state["repo_path"], fast_llm)
    prompt = f"""Analyze contracts in: {state['repo_path']}
User context: {state['user_instructions']}
Priority targets: {', '.join(state['target_contracts']) if state['target_contracts'] else 'all contracts'}
Execute full Phase 1 analysis."""
    result = agent.invoke({"messages": [{"role": "user", "content": prompt}]})
    last = result["messages"][-1].content if result.get("messages") else ""
    return {**state, "contract_map": last, "current_phase": 2}


def functionality_selector_node(state: BugBountyState) -> BugBountyState:
    console.print(Panel("[bold yellow]Selecting Target Functionality[/bold yellow]"))
    selected = state.get("selected_functionality")
    if not selected:
        kws = ["liquidat", "stak", "swap", "mint", "burn", "borrow", "lend",
               "oracle", "governance", "vault", "bridge", "flash", "withdraw", "deposit"]
        instructions_lower = state.get("user_instructions", "").lower()
        for kw in kws:
            if kw in instructions_lower:
                selected = kw + " functionality"
                break
        if not selected:
            selected = "core contract functionality (most critical)"
    console.print(f"[green]Functionality: {selected}[/green]")
    return {**state, "selected_functionality": selected}


def formal_verifier_node(state: BugBountyState) -> BugBountyState:
    console.print(Panel("[bold yellow]Phase 2: Formal Verification[/bold yellow]"))
    reasoning_llm, _ = get_llms()
    from agents.formal_verifier import create_formal_verifier
    agent = create_formal_verifier(state["repo_path"], reasoning_llm)
    prompt = f"""Formal verification for: {state['selected_functionality']}
Contract map context: {(state.get('contract_map') or '')[:2000]}
Repo: {state['repo_path']} | Targets: {', '.join(state['target_contracts']) if state['target_contracts'] else 'all'}
Instructions: {state['user_instructions']}
Execute full Phase 2."""
    result = agent.invoke({"messages": [{"role": "user", "content": prompt}]})
    last = result["messages"][-1].content if result.get("messages") else ""
    return {**state, "formal_analysis": last, "current_phase": 3}


def threat_modeler_node(state: BugBountyState) -> BugBountyState:
    console.print(Panel("[bold yellow]Phase 3: Threat Modeling[/bold yellow]"))
    reasoning_llm, _ = get_llms()
    from agents.threat_modeler import create_threat_modeler
    agent = create_threat_modeler(state["repo_path"], reasoning_llm)
    prompt = f"""Threat modeling for: {state['selected_functionality']}
Formal analysis in /workspace/formal_analysis.md
Repo: {state['repo_path']} | Instructions: {state['user_instructions']}
Execute full Phase 3. Be adversarial."""
    result = agent.invoke({"messages": [{"role": "user", "content": prompt}]})
    last = result["messages"][-1].content if result.get("messages") else ""
    return {**state, "threat_model": last, "current_phase": 4}


def bug_hunter_node(state: BugBountyState) -> BugBountyState:
    console.print(Panel("[bold red]Phase 4: Bug Objectives[/bold red]"))
    reasoning_llm, _ = get_llms()
    os.makedirs("output", exist_ok=True)
    from agents.bug_hunter import create_bug_hunter
    agent = create_bug_hunter("./output", reasoning_llm)
    prompt = f"""Generate bug objectives for: {state['selected_functionality']}
Analyses in /workspace/. Repo: {state['repo_path']}
Scope: {state['user_instructions']}
Execute full Phase 4."""
    result = agent.invoke({"messages": [{"role": "user", "content": prompt}]})
    last = result["messages"][-1].content if result.get("messages") else ""
    return {**state, "bug_objectives": last, "current_phase": 5}


def symbolic_mode_selector_node(state: BugBountyState) -> Command:
    console.print(Panel(
        "[bold magenta]Phase 5: Symbolic Execution Mode[/bold magenta]\n\n"
        "  [cyan]scribble[/cyan]  — Scribble annotations + Mythril symbolic execution\n"
        "  [cyan]halmos[/cyan]    — Symbolic Foundry tests + Halmos bounded model checking\n"
        "  [cyan]skip[/cyan]      — Skip symbolic execution\n",
        title="Select Mode"
    ))
    user_choice = interrupt({
        "question": "Choose symbolic execution mode",
        "options": ["scribble", "halmos", "skip"],
        "phase": 5
    })
    choice = str(user_choice).lower().strip()
    if choice not in ["scribble", "halmos", "skip"]:
        choice = "halmos"
    console.print(f"[green]Selected: {choice}[/green]")
    return Command(
        update={"symbolic_mode": choice, "current_phase": 5},
        goto="scribble_agent" if choice == "scribble" else "halmos_agent" if choice == "halmos" else "results_analyzer"
    )


def scribble_mythril_node(state: BugBountyState) -> BugBountyState:
    console.print(Panel("[bold yellow]Phase 5a: Scribble + Mythril[/bold yellow]"))
    reasoning_llm, _ = get_llms()
    from agents.scribble_mythril_agent import create_scribble_mythril_agent
    agent = create_scribble_mythril_agent(state["repo_path"], reasoning_llm)
    prompt = f"""Execute Scribble+Mythril analysis.
Bug objectives in ./output/bug_objectives.json | Formal analysis in ./workspace/formal_analysis.md
Repo: {state['repo_path']} | Targets: {', '.join(state['target_contracts'])}
Functionality: {state.get('selected_functionality')}
Prioritize Critical and High. Generate annotations, instrument, run Mythril."""
    result = agent.invoke({"messages": [{"role": "user", "content": prompt}]})
    last = result["messages"][-1].content if result.get("messages") else ""
    return {**state, "scribble_raw_results": last, "symbolic_raw_results": last}


def halmos_node(state: BugBountyState) -> BugBountyState:
    console.print(Panel("[bold yellow]Phase 5b: Halmos Symbolic Testing[/bold yellow]"))
    reasoning_llm, _ = get_llms()
    from agents.halmos_agent import create_halmos_agent
    agent = create_halmos_agent(state["repo_path"], reasoning_llm)
    prompt = f"""Execute Halmos symbolic testing.
Bug objectives in ./output/bug_objectives.json | Formal analysis in ./workspace/formal_analysis.md
Repo: {state['repo_path']} | Targets: {', '.join(state['target_contracts'])}
Functionality: {state.get('selected_functionality')}
Generate check_ prefixed tests with symbolic inputs. Run halmos. Collect counterexamples."""
    result = agent.invoke({"messages": [{"role": "user", "content": prompt}]})
    last = result["messages"][-1].content if result.get("messages") else ""
    return {**state, "halmos_raw_results": last, "symbolic_raw_results": last}


def results_analyzer_node(state: BugBountyState) -> BugBountyState:
    console.print(Panel("[bold red]Phase 6: Results Analysis[/bold red]"))
    reasoning_llm, _ = get_llms()
    os.makedirs("output", exist_ok=True)
    from agents.results_analyzer import create_results_analyzer
    agent = create_results_analyzer("./output", reasoning_llm)
    mode = state.get("symbolic_mode", "unknown")
    prompt = f"""Analyze symbolic execution results (mode: {mode}).
Results in ./workspace/scribble_results.json or ./workspace/halmos_results.json
Original objectives in ./output/bug_objectives.json
Classify each as CONFIRMED/REFUTED/INCONCLUSIVE with counterexamples.
Write ./output/confirmed_bugs.json and ./output/symbolic_results.md"""
    result = agent.invoke({"messages": [{"role": "user", "content": prompt}]})
    last = result["messages"][-1].content if result.get("messages") else ""
    return {**state, "final_report": last, "current_phase": 6}


def build_graph():
    graph = StateGraph(BugBountyState)
    graph.add_node("orchestrator", orchestrator_node)
    graph.add_node("analyzer", contract_analyzer_node)
    graph.add_node("func_selector", functionality_selector_node)
    graph.add_node("formal_verifier", formal_verifier_node)
    graph.add_node("threat_modeler", threat_modeler_node)
    graph.add_node("bug_hunter", bug_hunter_node)
    graph.add_node("symbolic_selector", symbolic_mode_selector_node)
    graph.add_node("scribble_agent", scribble_mythril_node)
    graph.add_node("halmos_agent", halmos_node)
    graph.add_node("results_analyzer", results_analyzer_node)

    graph.add_edge(START, "orchestrator")
    graph.add_edge("orchestrator", "analyzer")
    graph.add_edge("analyzer", "func_selector")
    graph.add_edge("func_selector", "formal_verifier")
    graph.add_edge("formal_verifier", "threat_modeler")
    graph.add_edge("threat_modeler", "bug_hunter")
    graph.add_edge("bug_hunter", "symbolic_selector")
    graph.add_edge("scribble_agent", "results_analyzer")
    graph.add_edge("halmos_agent", "results_analyzer")
    graph.add_edge("results_analyzer", END)

    checkpointer = SqliteSaver.from_conn_string("./bugbounty_checkpoints.db")
    return graph.compile(checkpointer=checkpointer)


if __name__ == "__main__":
    app = typer.Typer()

    @app.command()
    def run(
        repo_path: str = typer.Argument(...),
        instructions: str = typer.Option("Analyze all contracts for vulnerabilities.", "--instructions", "-i"),
        functionality: Optional[str] = typer.Option(None, "--functionality", "-f"),
        thread_id: str = typer.Option("session-1", "--thread", "-t"),
        resume_with: Optional[str] = typer.Option(None, "--resume", "-r",
            help="Resume HITL-paused session: scribble | halmos | skip")
    ):
        graph = build_graph()
        config = {"configurable": {"thread_id": thread_id}}

        if resume_with:
            console.print(f"[cyan]Resuming {thread_id} with: {resume_with}[/cyan]")
            result = graph.invoke(Command(resume=resume_with), config=config)
        else:
            initial_state = {
                "repo_path": os.path.abspath(repo_path),
                "user_instructions": instructions,
                "target_contracts": [],
                "selected_functionality": functionality,
                "symbolic_mode": None,
                "contract_map": None, "functionalities": None,
                "formal_analysis": None, "threat_model": None,
                "bug_objectives": None, "scribble_raw_results": None,
                "halmos_raw_results": None, "symbolic_raw_results": None,
                "confirmed_bugs": None, "final_report": None,
                "current_phase": 0, "errors": [], "messages": [],
            }
            result = graph.invoke(initial_state, config=config)

        if result and "__interrupt__" in result:
            data = result["__interrupt__"][0].value
            console.print(Panel(
                f"[yellow]Paused at HITL checkpoint.[/yellow]\n\n"
                f"Question: {data.get('question')}\n"
                f"Options: {data.get('options')}\n\n"
                f"Resume commands:\n"
                f"  python graph.py {repo_path} --thread {thread_id} --resume scribble\n"
                f"  python graph.py {repo_path} --thread {thread_id} --resume halmos\n"
                f"  python graph.py {repo_path} --thread {thread_id} --resume skip",
                title="⏸ Waiting for Input"
            ))
        else:
            console.print(Panel("[bold green]Analysis Complete![/bold green]"))
            console.print("[cyan]output/bug_objectives.json[/cyan]")
            console.print("[cyan]output/confirmed_bugs.json[/cyan]")
            console.print("[cyan]output/symbolic_results.md[/cyan]")
            console.print("[cyan]output/final_report.md[/cyan]")

    app()

import os
import json
import subprocess
from pathlib import Path
from langchain_core.tools import tool


def _run(cmd: str, cwd: str = ".", timeout: int = 300) -> dict:
    try:
        r = subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True, timeout=timeout)
        return {"stdout": r.stdout, "stderr": r.stderr, "returncode": r.returncode, "success": r.returncode == 0}
    except subprocess.TimeoutExpired:
        return {"stdout": "", "stderr": f"Timeout after {timeout}s", "returncode": -1, "success": False}
    except Exception as e:
        return {"stdout": "", "stderr": str(e), "returncode": -1, "success": False}


@tool
def install_scribble_mythril() -> str:
    """Install eth-scribble and mythril if not already installed."""
    results = {}
    if subprocess.run("which scribble", shell=True, capture_output=True).returncode != 0:
        r = _run("npm install -g eth-scribble")
        results["scribble"] = "ok" if r["success"] else r["stderr"]
    else:
        results["scribble"] = "already_installed"
    if subprocess.run("which myth", shell=True, capture_output=True).returncode != 0:
        r = _run("pip install -U mythril")
        results["mythril"] = "ok" if r["success"] else r["stderr"]
    else:
        results["mythril"] = "already_installed"
    return json.dumps(results)


@tool
def install_halmos() -> str:
    """Install halmos using uv."""
    if subprocess.run("which uv", shell=True, capture_output=True).returncode != 0:
        r = _run("curl -LsSf https://astral.sh/uv/install.sh | sh")
        if not r["success"]:
            return json.dumps({"error": "uv install failed", "stderr": r["stderr"]})
    r = _run("uv tool install --python 3.12 halmos")
    return json.dumps({"success": r["success"], "stdout": r["stdout"], "stderr": r["stderr"]})


@tool
def write_annotated_contract(filename: str, content: str) -> str:
    """Write a Scribble-annotated Solidity contract to symbolic/annotated/."""
    output_dir = Path("./symbolic/annotated")
    output_dir.mkdir(parents=True, exist_ok=True)
    filepath = output_dir / filename
    filepath.write_text(content)
    return json.dumps({"written": str(filepath)})


@tool
def run_scribble_instrument(contract_path: str) -> str:
    """Run scribble to instrument a contract with its annotations."""
    instrumented_path = contract_path.replace(".sol", ".instrumented.sol")
    r = _run(f"scribble --output-mode files --instrumented-output {instrumented_path} {contract_path}", timeout=120)
    return json.dumps({"success": r["success"], "instrumented_path": instrumented_path if r["success"] else None, "stdout": r["stdout"], "stderr": r["stderr"]})


@tool
def run_mythril_analyze(contract_path: str, depth: int = 2, timeout: int = 120) -> str:
    """Run mythril symbolic execution on an instrumented contract."""
    r = _run(f"myth analyze {contract_path} -t {depth} --execution-timeout {timeout} --output json", timeout=timeout + 30)
    return json.dumps({"success": r["success"], "raw_output": r["stdout"], "stderr": r["stderr"], "contract": contract_path})


@tool
def write_halmos_test(filename: str, content: str) -> str:
    """Write a Halmos symbolic test file to symbolic/halmos_tests/."""
    output_dir = Path("./symbolic/halmos_tests")
    output_dir.mkdir(parents=True, exist_ok=True)
    filepath = output_dir / filename
    filepath.write_text(content)
    return json.dumps({"written": str(filepath)})


@tool
def run_halmos(test_dir: str = "./symbolic/halmos_tests", extra_args: str = "") -> str:
    """Run Halmos symbolic execution on the test directory."""
    r = _run(f"halmos --root {test_dir} {extra_args} --json", timeout=600)
    return json.dumps({"success": r["success"], "raw_output": r["stdout"], "stderr": r["stderr"]})


@tool
def read_workspace_file(path: str) -> str:
    """Read a file from workspace or output directories."""
    try:
        return Path(path).read_text()
    except Exception as e:
        return f"Error: {str(e)}"


@tool
def write_output_file(path: str, content: str) -> str:
    """Write content to an output file."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content)
    return json.dumps({"written": str(p), "size": len(content)})

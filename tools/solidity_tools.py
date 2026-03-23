import os
import json
from pathlib import Path
from langchain_core.tools import tool
from langchain_fireworks import ChatFireworks
from langchain_core.messages import HumanMessage, SystemMessage
from dotenv import load_dotenv

load_dotenv()


def _get_llm(fast: bool = True):
    model = (
        "accounts/fireworks/models/llama-v3p3-70b-instruct"
        if fast else
        "accounts/fireworks/models/deepseek-r1"
    )
    return ChatFireworks(
        model=model,
        fireworks_api_key=os.environ["FIREWORKS_API_KEY"],
        temperature=0,
        max_tokens=8000,
    )


def _ask_llm(system: str, user: str, fast: bool = True) -> str:
    llm = _get_llm(fast=fast)
    response = llm.invoke([SystemMessage(content=system), HumanMessage(content=user)])
    return response.content


@tool
def list_solidity_files(repo_path: str) -> str:
    """List all Solidity files in a repository, excluding build/dependency folders."""
    sol_files = []
    skip_dirs = {'node_modules', '.git', 'lib', 'artifacts', 'cache', 'out', 'build', '.deps'}
    for root, dirs, files in os.walk(repo_path):
        dirs[:] = [d for d in dirs if d not in skip_dirs]
        for f in files:
            if f.endswith('.sol'):
                sol_files.append(os.path.join(root, f))
    return json.dumps(sol_files, indent=2)


@tool
def read_solidity_contract(path: str) -> str:
    """Read a Solidity contract and use an LLM to extract complete structured metadata."""
    try:
        content = Path(path).read_text()
    except Exception as e:
        return json.dumps({"error": str(e), "path": path})

    system = "You are a Solidity smart contract parser. Extract structured metadata. Respond with valid JSON only, no markdown."
    user = f"""Analyze this Solidity contract and return a JSON object with exactly these fields:
{{
  "contract_name": "string", "path": "{path}", "solidity_version": "string", "license": "string",
  "contract_type": "contract|interface|library|abstract", "inherits": [], "imports": [],
  "state_variables": [{{"name":"","type":"","visibility":"","mutability":""}}],
  "functions": [{{"name":"","visibility":"","mutability":"","modifiers":[],"parameters":[],"returns":[],"calls_external":false,"has_low_level_call":false}}],
  "modifiers": [], "events": [], "errors": [],
  "constructor": {{"exists":false,"payable":false,"params":[]}},
  "uses_assembly": false, "uses_delegatecall": false, "uses_selfdestruct": false,
  "upgradeable_pattern": false,
  "semantic_summary": "2-3 sentence description"
}}
CONTRACT SOURCE:
{content}"""

    result = _ask_llm(system, user, fast=True)
    try:
        parsed = json.loads(result)
        parsed["raw_content"] = content
        return json.dumps(parsed, indent=2)
    except json.JSONDecodeError:
        return json.dumps({"raw_content": content, "llm_analysis": result, "path": path})


@tool
def extract_call_graph(contract_content: str) -> str:
    """Use an LLM to build a semantic call graph identifying reentrancy and external call risks."""
    system = "You are a smart contract security analyst. Respond with valid JSON only."
    user = f"""Analyze this Solidity contract's call graph and return JSON:
{{
  "internal_calls": [{{"caller":"","callee":"","call_type":"internal"}}],
  "external_calls": [{{"caller":"","target":"","method":"","call_type":""}}],
  "state_changes_after_external_call": [{{"function":"","description":""}}],
  "reentrancy_risk_functions": [{{"function":"","reason":"","severity":"high|medium|low"}}],
  "cross_contract_dependencies": [],
  "callback_vectors": [],
  "summary": ""
}}
CONTRACT SOURCE:
{contract_content}"""
    result = _ask_llm(system, user, fast=True)
    try:
        return json.dumps(json.loads(result), indent=2)
    except json.JSONDecodeError:
        return result


@tool
def detect_vulnerability_patterns(contract_content: str) -> str:
    """Use an LLM to perform deep semantic vulnerability detection on a Solidity contract."""
    system = "You are an elite smart contract security auditor. Perform semantic analysis, not just pattern matching. Respond with valid JSON only."
    user = f"""Perform comprehensive vulnerability analysis. Return JSON:
{{
  "detected_vulnerabilities": [{{
    "id":"VULN-001","name":"","category":"Reentrancy|Access Control|Arithmetic|Oracle|Logic Error|DoS|Front-running|Initialization|Storage|Randomness|Timestamp|Low-level Call|Other",
    "severity":"Critical|High|Medium|Low|Informational","affected_function":"","affected_lines_description":"",
    "description":"","exploitability":"Easy|Medium|Hard","confidence":"High|Medium|Low"
  }}],
  "secure_patterns_detected": [], "missing_security_patterns": [],
  "overall_risk_score": "Critical|High|Medium|Low",
  "total_vulnerabilities_found": 0, "auditor_notes": ""
}}
CONTRACT SOURCE:
{contract_content}"""
    result = _ask_llm(system, user, fast=False)
    try:
        return json.dumps(json.loads(result), indent=2)
    except json.JSONDecodeError:
        return result


@tool
def classify_swc(vulnerability_description: str) -> str:
    """Use an LLM to classify a vulnerability according to the SWC registry and CWE."""
    system = "You are a smart contract security classifier with complete knowledge of SWC and CWE registries. Respond with valid JSON only."
    user = f"""Classify this vulnerability:
DESCRIPTION: {vulnerability_description}
Return JSON: {{
  "swc_id":"SWC-XXX","swc_title":"","swc_description":"","cwe_ids":[],
  "owasp_category":"","remediation":"","references":[],
  "closest_matches":[{{"swc":"","title":"","relevance":"High|Medium|Low"}}]
}}"""
    result = _ask_llm(system, user, fast=True)
    try:
        return json.dumps(json.loads(result), indent=2)
    except json.JSONDecodeError:
        return result


@tool
def generate_poc_template(bug_type: str, contract_name: str, function_name: str) -> str:
    """Use an LLM to generate a complete, realistic Foundry PoC test for a specific vulnerability."""
    system = "You are a senior smart contract security researcher. Generate complete compilable Foundry exploit PoC tests. Return only Solidity code, no markdown fences."
    user = f"""Generate a complete Foundry PoC test:
Bug Type: {bug_type}
Target Contract: {contract_name}
Target Function: {function_name}
Requirements:
- Complete Foundry test file with SPDX and pragma
- Attacker contract if needed
- setUp() with realistic initial state
- test_{bug_type.lower().replace(' ','_')}_{function_name}() main test
- TODO comments where auditor fills contract-specific details
- assertEq/assertLt/assertGt assertions proving the bug
- vm.prank(), vm.deal(), vm.warp() where appropriate
- Step-by-step attack comments"""
    return _ask_llm(system, user, fast=False)


@tool
def analyze_functionality_semantics(contracts_content: str, functionality_name: str) -> str:
    """Use an LLM to perform deep semantic analysis of a specific functionality across multiple contracts."""
    system = "You are a senior DeFi security auditor. Analyze functionality holistically across contracts. Respond with valid JSON only."
    user = f"""Perform deep semantic analysis of '{functionality_name}' across these contracts:
{contracts_content}
Return JSON: {{
  "functionality_name":"{functionality_name}","description":"",
  "entry_points":[],"execution_flow":[{{"step":1,"function":"","contract":"","description":""}}],
  "data_flow":[{{"variable":"","from":"","to":"","transformation":""}}],
  "economic_model":"","trust_assumptions":[],"privilege_model":[],
  "state_transitions":[{{"from_state":"","to_state":"","trigger":"","guard":""}}],
  "critical_parameters":[{{"name":"","impact":"","who_controls":""}}],
  "composability_risks":[],"business_logic_complexity":"Low|Medium|High|Very High"
}}"""
    result = _ask_llm(system, user, fast=False)
    try:
        return json.dumps(json.loads(result), indent=2)
    except json.JSONDecodeError:
        return result

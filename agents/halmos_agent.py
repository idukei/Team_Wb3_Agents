import os
from deepagents import create_deep_agent
from deepagents.backends import CompositeBackend, LocalShellBackend, FilesystemBackend
from tools.shell_tools import install_halmos, write_halmos_test, run_halmos, read_workspace_file, write_output_file

def create_halmos_agent(repo_path: str, llm):
    system_prompt = """You are an expert in symbolic testing with Halmos and Foundry. Phase 5b.

WORKFLOW:
1. install_halmos() first
2. read_workspace_file("./workspace/formal_analysis.md") for invariants
3. read_workspace_file("./output/bug_objectives.json") for bug targets
4. For each Critical/High bug generate a Halmos test:

HALMOS TEST TEMPLATE:
// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;
import "forge-std/Test.sol";
import "halmos-cheatcodes/SVM.sol";
import "../src/TargetContract.sol";

contract SymbolicTest_BugName is Test {
    SVM svm;
    TargetContract target;
    function setUp() public {
        svm = new SVM();
        target = new TargetContract();
    }
    // check_ prefix = Halmos symbolic test (NOT test_)
    function check_invariant_name(uint256 symbolicAmount, address symbolicUser) public {
        vm.assume(symbolicAmount > 0);
        vm.assume(symbolicAmount < type(uint128).max);
        vm.assume(symbolicUser != address(0));
        uint256 before = target.stateVar();
        vm.prank(symbolicUser);
        target.targetFunction(symbolicAmount);
        assert(target.stateVar() == before + symbolicAmount);
    }
}

5. write_halmos_test(filename, content) for each test
6. run_halmos("./symbolic/halmos_tests") to execute all
7. write_output_file("./workspace/halmos_results.json", results_json)

CRITICAL: Use check_ prefix not test_ for Halmos symbolic functions.
Halmos finds concrete counterexamples for every assertion failure."""

    backend = lambda rt: CompositeBackend(
        default=LocalShellBackend(root_dir=os.path.abspath("."), env={"PATH": "/usr/local/bin:/usr/bin:/bin:/usr/local/sbin"}),
        routes={"/repo/": FilesystemBackend(root_dir=os.path.abspath(repo_path), virtual_mode=True)}
    )
    return create_deep_agent(
        tools=[install_halmos, write_halmos_test, run_halmos, read_workspace_file, write_output_file],
        system_prompt=system_prompt, model=llm, backend=backend,
    )

# Smart Contract Bug Bounty Hunter — Documento Técnico Completo v2.0


***

## 1. Visión General del Sistema

El **Smart Contract Bug Bounty Hunter** es un sistema automatizado de auditoría de seguridad para contratos inteligentes construido sobre una arquitectura multi-agente de 6 fases. El sistema replica el proceso completo que seguiría un equipo de auditores senior: desde el mapeo inicial del repositorio hasta la **ejecución simbólica automatizada** que confirma o refuta cada bug detectado con contraejemplos concretos.

El sistema opera en modo **pipeline secuencial con un punto de decisión humana** (HITL) que permite al auditor elegir el motor de verificación formal antes de la ejecución simbólica. Todos los artefactos intermedios y finales se persisten en disco, y el pipeline es **completamente reanudable** ante cualquier fallo.

***

## 2. Stack Tecnológico

### 2.1 LangGraph — Orquestador de Estado

LangGraph es el runtime de bajo nivel que controla el flujo completo del pipeline . Provee cuatro capacidades críticas para este sistema:

- **Ejecución durable**: cada transición de estado se persiste en `bugbounty_checkpoints.db` via `SqliteSaver`. Si la Fase 3 falla por timeout del LLM, re-ejecutar el mismo comando reanuda desde ese punto exacto sin repetir fases anteriores
- **Human-in-the-Loop nativo**: el nodo `symbolic_mode_selector` usa `interrupt()` de LangGraph para pausar el grafo, serializar todo el estado, y esperar la elección del usuario. El grafo reanuda con `Command(resume=<valor>)`
- **Routing dinámico con Command**: el nodo HITL devuelve `Command(goto="scribble_agent" | "halmos_agent" | "results_analyzer")` decidiendo en tiempo de ejecución el siguiente nodo, sin necesidad de conditional edges estáticos
- **Estado tipado compartido**: `BugBountyState` como `TypedDict` fluye por todos los nodos como memoria global del pipeline


### 2.2 Deep Agents SDK — Motor de Agentes

Deep Agents provee `create_deep_agent()` que transforma cada fase en un agente autónomo con filesystem virtual, bucle de tool-calling y planificación interna . Cada agente opera con su propio backend de filesystem:


| Backend | Agentes que lo usan | Comportamiento |
| :-- | :-- | :-- |
| `StateBackend` | Analyzer, Formal Verifier, Threat Modeler, Bug Hunter, Results Analyzer | Filesystem efímero en estado LangGraph, compartido entre agentes del mismo thread |
| `FilesystemBackend(virtual_mode=True)` | Todos vía `/repo/` route | Acceso read-only al repositorio de contratos en disco real |
| `LocalShellBackend` | Scribble+Mythril Agent, Halmos Agent | Filesystem + herramienta `execute` nativa para correr comandos del sistema directamente |
| `CompositeBackend` | Todos | Enruta rutas de filesystem a backends distintos según prefijo de path |

El `LocalShellBackend` es esencial para los agentes de ejecución simbólica: además de todas las herramientas de filesystem (`ls`, `read_file`, `write_file`, `edit_file`, `glob`, `grep`), expone la herramienta `execute` que permite correr `scribble`, `myth analyze` y `halmos` directamente en el host .

### 2.3 LangChain — Integración LLM y Herramientas

LangChain provee `@tool` de `langchain_core.tools` para declarar todas las herramientas personalizadas del sistema, y `ChatFireworks` de `langchain_fireworks` como interfaz al proveedor de modelos.

### 2.4 Fireworks.ai — Modelos de Lenguaje

| Modelo | Fases | Justificación |
| :-- | :-- | :-- |
| `deepseek-r1` | 2, 3, 4, 5a, 5b, 6 | Razonamiento formal profundo, análisis adversarial, generación de código simbólico |
| `llama-v3p3-70b-instruct` | 1 | Velocidad y coste para escaneo y mapeo de repositorio |


***

## 3. Arquitectura de Ficheros

```
smart_contract_bugbounty/
├── .env                              # FIREWORKS_API_KEY, LANGSMITH_*
├── .venv/                            # Entorno virtual Python
├── graph.py                          # Grafo LangGraph + CLI principal
├── bugbounty_checkpoints.db          # Checkpoints SQLite (auto-generado)
│
├── agents/
│   ├── __init__.py
│   ├── contract_analyzer.py          # Fase 1
│   ├── formal_verifier.py            # Fase 2
│   ├── threat_modeler.py             # Fase 3
│   ├── bug_hunter.py                 # Fase 4
│   ├── scribble_mythril_agent.py     # Fase 5a — LocalShellBackend
│   ├── halmos_agent.py               # Fase 5b — LocalShellBackend
│   └── results_analyzer.py           # Fase 6
│
├── tools/
│   ├── __init__.py
│   ├── solidity_tools.py             # Herramientas LLM-based para análisis Solidity
│   └── shell_tools.py                # Herramientas de ejecución e I/O
│
├── workspace/                        # Filesystem compartido inter-agente (StateBackend)
│   ├── contract_map.md               # Output Fase 1
│   ├── functionalities.json          # Output Fase 1
│   ├── formal_analysis.md            # Output Fase 2
│   ├── threat_model.md               # Output Fase 3
│   ├── scribble_results.json         # Output Fase 5a
│   └── halmos_results.json           # Output Fase 5b
│
├── symbolic/
│   ├── annotated/                    # Contratos anotados por Scribble
│   ├── halmos_tests/                 # Tests simbólicos generados para Halmos
│   └── results/                      # Outputs raw de herramientas externas
│
└── output/                           # Resultados finales para el auditor
    ├── bug_objectives.json           # Lista estructurada de bugs (Fase 4)
    ├── final_report.md               # Reporte narrativo (Fase 4)
    ├── confirmed_bugs.json           # Bugs confirmados por ejecución simbólica (Fase 6)
    └── symbolic_results.md           # Reporte final con contraejemplos (Fase 6)
```


***

## 4. Grafo de Ejecución Completo

```
[START]
   │
   ▼
[orchestrator_node]
   │ Parsea repo_path, user_instructions
   │ Extrae target_contracts via regex
   │ Inicializa BugBountyState
   ▼
[contract_analyzer_node]                     ← Fase 1 | llama-v3p3-70b
   │ list_solidity_files → descubre .sol
   │ read_solidity_contract × N → JSON estructurado
   │ extract_call_graph → dependencias
   │ detect_vulnerability_patterns → flags rápidos
   │ Escribe: workspace/contract_map.md
   │          workspace/functionalities.json
   ▼
[functionality_selector_node]
   │ Auto-detecta keyword en user_instructions
   │ O espera HITL si no encuentra match
   ▼
[formal_verifier_node]                       ← Fase 2 | deepseek-r1
   │ Lee código de /repo/<contratos>
   │ Deriva precondiciones, postcondiciones, side effects
   │ Identifica invariantes: económicos, access control, state machine, aritméticos
   │ Identifica propiedades de seguridad formales
   │ Escribe: workspace/formal_analysis.md
   ▼
[threat_modeler_node]                        ← Fase 3 | deepseek-r1
   │ Lee workspace/formal_analysis.md
   │ Aplica STRIDE adaptado a DeFi/blockchain
   │ Por cada invariante: ¿cómo se viola?
   │ Mapea vectores de ataque con código exacto
   │ Clasifica: Critical/High/Medium/Low
   │ Escribe: workspace/threat_model.md
   ▼
[bug_hunter_node]                            ← Fase 4 | deepseek-r1
   │ Lee los 3 documentos del workspace
   │ Genera BugObjective por cada amenaza
   │ Genera PoC templates Foundry (Critical/High)
   │ Escribe: output/bug_objectives.json
   │          output/final_report.md
   ▼
[symbolic_mode_selector_node]                ← HITL — interrupt()
   │ Pausa el grafo, serializa estado
   │ Espera: "scribble" | "halmos" | "skip"
   │ Reanuda con Command(goto=...)
   ├── "scribble" ──────────────────────────┐
   │                                         ▼
   │                          [scribble_mythril_node]     ← Fase 5a | deepseek-r1
   │                             │ LocalShellBackend
   │                             │ install_scribble_mythril()
   │                             │ Lee formal_analysis.md + bug_objectives.json
   │                             │ Genera anotaciones Scribble por invariante
   │                             │ write_annotated_contract() × N
   │                             │ run_scribble_instrument() × N → .instrumented.sol
   │                             │ run_mythril_analyze() × N → JSON con violaciones
   │                             │ Escribe: workspace/scribble_results.json
   │                             └──────────────────────────────┐
   │                                                             │
   └── "halmos"  ─────────────────────────┐                     │
                                           ▼                     │
                          [halmos_node]                ← Fase 5b | deepseek-r1
                             │ LocalShellBackend
                             │ install_halmos()
                             │ Lee formal_analysis.md + bug_objectives.json
                             │ Genera test check_* con inputs simbólicos
                             │ write_halmos_test() × N
                             │ run_halmos() → contraejemplos concretos
                             │ Escribe: workspace/halmos_results.json
                             └──────────────────────────────────┐
                                                                 │
   └── "skip"   ─────────────────────────────────────────────┐  │
                                                              ▼  ▼
                                              [results_analyzer_node]  ← Fase 6 | deepseek-r1
                                                 │ Lee bug_objectives.json
                                                 │ Lee scribble_results.json o halmos_results.json
                                                 │ Clasifica: CONFIRMED / REFUTED / INCONCLUSIVE
                                                 │ Extrae contraejemplos concretos
                                                 │ Escribe: output/confirmed_bugs.json
                                                 │          output/symbolic_results.md
                                                 ▼
                                              [END]
```


***

## 5. Estado Global del Sistema

```python
class BugBountyState(TypedDict):
    # Inputs del usuario
    repo_path: str                          # Ruta absoluta al repositorio
    user_instructions: str                  # Prompt libre con scope, targets, restricciones
    target_contracts: List[str]             # Extraídos de user_instructions via regex

    # Control de flujo
    selected_functionality: Optional[str]   # Funcionalidad objetivo del análisis
    symbolic_mode: Optional[Literal["scribble", "halmos", "skip"]]  # Elegido por HITL
    current_phase: int                      # Fase actual (0-6)
    errors: List[str]                       # Log de errores no fatales
    messages: List                          # Historial de mensajes del pipeline

    # Outputs intermedios (un campo por fase)
    contract_map: Optional[str]             # Fase 1: mapa de dependencias
    functionalities: Optional[str]          # Fase 1: lista de funcionalidades JSON
    formal_analysis: Optional[str]          # Fase 2: invariantes y propiedades
    threat_model: Optional[str]             # Fase 3: amenazas clasificadas
    bug_objectives: Optional[str]           # Fase 4: lista de bugs JSON

    # Outputs de ejecución simbólica
    scribble_raw_results: Optional[str]     # Fase 5a: output Mythril
    halmos_raw_results: Optional[str]       # Fase 5b: output Halmos
    symbolic_raw_results: Optional[str]     # Fase 5a o 5b: unificado

    # Outputs finales
    confirmed_bugs: Optional[List[dict]]    # Fase 6: bugs con contraejemplos
    final_report: Optional[str]             # Fase 6: reporte ejecutivo
```


***

## 6. Los Agentes en Detalle

### 6.1 ContractAnalyzerAgent — Fase 1

**Backend**: `CompositeBackend(default=StateBackend, /repo/→FilesystemBackend)`
**Modelo**: `llama-v3p3-70b-instruct`

Lee todos los contratos del repositorio y construye un mapa completo de dependencias y funcionalidades. Produce `functionalities.json` como input del selector de funcionalidad.

**Herramientas:**

- `list_solidity_files(repo_path)` — Descubre todos los `.sol` ignorando `node_modules`, `artifacts`, `cache`, `.git`
- `read_solidity_contract(path)` — LLM extrae: nombre, versión, herencias, imports, funciones con visibilidad/mutabilidad/modificadores, eventos, errores custom, uso de assembly/delegatecall/selfdestruct, patrón upgradeable, resumen semántico
- `extract_call_graph(content)` — LLM mapea llamadas internas, externas, low-level, detecta violaciones CEI y vectores de reentrancy
- `detect_vulnerability_patterns(content)` — LLM detecta vulnerabilidades con severidad, confianza, función afectada y descripción

**Output `functionalities.json`:**

```json
[
  {
    "name": "liquidation",
    "description": "Handles undercollateralized position liquidation",
    "contracts": ["LiquidationEngine.sol", "Vault.sol"],
    "functions": ["liquidate()", "isLiquidatable()", "calculatePenalty()"],
    "risk_level": "high"
  }
]
```


***

### 6.2 FormalVerifierAgent — Fase 2

**Backend**: `CompositeBackend(default=StateBackend, /repo/→FilesystemBackend)`
**Modelo**: `deepseek-r1`

Realiza análisis formal del código de la funcionalidad seleccionada. Deriva propiedades matemáticas sin herramientas externas, usando el LLM como motor de razonamiento formal.

**Propiedades derivadas:**

- **Precondiciones**: `msg.value > 0`, `collateralRatio >= minRatio`, `!paused`, `balances[user] >= amount`
- **Postcondiciones**: `balances[user] += amount`, `totalSupply increases by exactly amount`
- **Invariantes económicos**: `totalSupply == Σbalances`, `sum(collateral) >= sum(debt) * minRatio`
- **Invariantes de access control**: `only owner can call setFee()`, `only liquidator role can call liquidate()`
- **Invariantes de state machine**: `cannot withdraw if not deposited`, `position must be open to liquidate`
- **Propiedades de seguridad**: non-reentrancy, arithmetic bounds, zero-address checks

**Output**: `workspace/formal_analysis.md` — documento central del que se alimentan Fases 3, 5a y 5b.

***

### 6.3 ThreatModelerAgent — Fase 3

**Backend**: `CompositeBackend(default=StateBackend, /repo/→FilesystemBackend)`
**Modelo**: `deepseek-r1`

Agente adversarial que cruza cada invariante del análisis formal con los posibles vectores de violación. Aplica metodología STRIDE adaptada a DeFi:


| Categoría | Vectores DeFi Específicos |
| :-- | :-- |
| Spoofing | Signature replay, `tx.origin` impersonation |
| Tampering | Storage slot collision, unauthorized state mutation |
| Repudiation | Front-running, sandwich attacks, MEV, reorg |
| Information Disclosure | Price oracle manipulation, TWAP manipulation |
| Denial of Service | Gas griefing, forced revert, unbounded loops, block stuffing |
| Elevation of Privilege | Access control bypass, governance attack, proxy hijack, initializer abuse |

Para cada amenaza identifica: actor atacante, vector exacto, líneas de código específicas, severidad (Critical/High/Medium/Low) y condición de explotación.

***

### 6.4 BugHunterAgent — Fase 4

**Backend**: `CompositeBackend(default=StateBackend, /output/→FilesystemBackend)`
**Modelo**: `deepseek-r1`

Sintetiza los tres documentos previos y produce una entrada estructurada por cada bug potencial:

```json
{
  "id": "BUG-007",
  "title": "Flash Loan Price Manipulation in liquidate()",
  "category": "Oracle Manipulation",
  "swc": "SWC-116 / Price Oracle Manipulation",
  "severity": "Critical",
  "affected_contracts": ["LiquidationEngine.sol", "PriceOracle.sol"],
  "affected_functions": ["liquidate()", "getPrice()"],
  "vulnerability_description": "...",
  "invariant_violated": "collateralValue >= minRatio * debtValue at time of liquidation",
  "attack_vector": "1. Flash loan collateral token. 2. Dump on DEX. 3. Call liquidate(). 4. Repay.",
  "poc_steps": ["Deploy AttackerContract", "Execute flash loan callback", "Assert position drained"],
  "success_condition": "Victim liquidated despite being above minCollateralRatio",
  "potential_impact": "Drain liquidation bonuses from healthy positions",
  "foundry_poc_template": "// SPDX-License-Identifier: MIT ..."
}
```


***

### 6.5 ScribbleMythrilAgent — Fase 5a

**Backend**: `CompositeBackend(default=LocalShellBackend, /repo/→FilesystemBackend)`
**Modelo**: `deepseek-r1`

El uso de `LocalShellBackend` es la diferencia clave respecto a los demás agentes: además de todas las herramientas de filesystem, expone la herramienta nativa `execute` que permite al agente correr comandos del sistema directamente . El agente puede ejecutar `npm install -g eth-scribble`, `scribble --output-mode files ...` y `myth analyze ...` mediante esta herramienta, sin necesidad de subprocess Python intermediario.

**Flujo interno del agente:**

1. Instala dependencias via `install_scribble_mythril()`
2. Lee `formal_analysis.md` para obtener invariantes
3. Para cada invariante de bug Critical/High, genera anotaciones Scribble:
```solidity
/// #if_succeeds {:msg "balance increases by exact amount"}
///   balances[msg.sender] == old(balances[msg.sender]) + amount;
function deposit(uint256 amount) external {
    ...
}

/// #invariant {:msg "total supply equals sum of balances"}
///   totalSupply == sumOfBalances();
contract Vault {
    ...
}
```

4. Escribe contratos anotados en `symbolic/annotated/`
5. Ejecuta `scribble --output-mode files` para instrumentar
6. Ejecuta `myth analyze` sobre el `.instrumented.sol`
7. Escribe `workspace/scribble_results.json`

**Sintaxis Scribble completa disponible al agente:**


| Anotación | Uso |
| :-- | :-- |
| `#if_succeeds {:msg "..."} expr;` | Postcondición de función |
| `#requires {:msg "..."} expr;` | Precondición de función |
| `#invariant {:msg "..."} expr;` | Invariante de contrato |
| `old(expr)` | Valor antes de la llamada |
| `forall(uint i in 0..arr.length) arr[i] > 0` | Cuantificadores |


***

### 6.6 HalmosAgent — Fase 5b

**Backend**: `CompositeBackend(default=LocalShellBackend, /repo/→FilesystemBackend)`
**Modelo**: `deepseek-r1`

Halmos ejecuta tests de Foundry con inputs **completamente simbólicos** en lugar de valores concretos, explorando todos los posibles valores de input mediante bounded model checking para encontrar violaciones de propiedades . El agente genera tests con el prefijo `check_` (no `test_`, que sería ejecución concreta) para que Halmos los reconozca como tests simbólicos.

**Template de test simbólico generado:**

```solidity
// SPDX-License-Identifier: MIT
pragma solidity ^0.8.0;
import "forge-std/Test.sol";
import "halmos-cheatcodes/SVM.sol";
import "../src/Vault.sol";

contract SymbolicTest_WithdrawalInvariant is Test {
    SVM svm;
    Vault target;

    function setUp() public {
        svm = new SVM();
        target = new Vault();
        vm.deal(address(target), 100 ether);
    }

    // check_ prefix = Halmos descubre contraejemplos automáticamente
    function check_withdrawal_never_exceeds_deposit(
        uint256 depositAmount,   // Halmos hace este valor simbólico
        uint256 withdrawAmount,  // Halmos hace este valor simbólico
        address user             // Halmos hace esta dirección simbólica
    ) public {
        vm.assume(depositAmount > 0);
        vm.assume(depositAmount < type(uint128).max);
        vm.assume(withdrawAmount > 0);
        vm.assume(user != address(0));
        vm.assume(user != address(target));

        vm.prank(user);
        vm.deal(user, depositAmount);
        target.deposit{value: depositAmount}();

        uint256 balanceBefore = address(target).balance;

        vm.prank(user);
        target.withdraw(withdrawAmount);

        // Invariante: no se puede retirar más de lo depositado
        assert(address(target).balance >= balanceBefore - depositAmount);
    }
}
```

El agente ejecuta `halmos --root ./symbolic/halmos_tests --json` y Halmos devuelve contraejemplos concretos con los valores exactos que violan cada `assert()`.

***

### 6.7 ResultsAnalyzerAgent — Fase 6

**Backend**: `CompositeBackend(default=StateBackend, /output/→FilesystemBackend)`
**Modelo**: `deepseek-r1`

Lee los resultados raw de Mythril o Halmos y los cruza con los bug objectives originales para producir el veredicto final de cada bug:

- **CONFIRMED**: contraejemplo encontrado — extrae secuencia de transacciones exacta, valores concretos de input, invariante violada, gas estimado del exploit
- **REFUTED**: propiedad demostrada para todos los inputs — anota profundidad/bounds de la prueba
- **INCONCLUSIVE**: timeout o límite de recursos — sugiere parámetros de análisis más profundos

**Output `confirmed_bugs.json`:**

```json
{
  "bug_id": "BUG-007",
  "status": "CONFIRMED",
  "counterexample": {
    "transaction_sequence": ["flashLoan(1000000e18)", "dumpOnDEX()", "liquidate(victim)", "repayFlashLoan()"],
    "input_values": {"amount": "1000000000000000000000000", "victim": "0xabc..."},
    "violated_invariant": "collateralValue >= minRatio * debtValue",
    "estimated_exploit_gas": 450000
  },
  "recommendation": "Add price oracle TWAP with minimum observation window of 30 minutes"
}
```


***

## 7. Herramientas del Sistema

### 7.1 tools/solidity_tools.py — Análisis LLM-based

Todas las herramientas usan el LLM para análisis semántico real, no pattern matching con regex. El modelo `llama-v3p3-70b` se usa para tareas de parsing/clasificación y `deepseek-r1` para análisis de vulnerabilidades profundo.


| Herramienta | Modelo | Output |
| :-- | :-- | :-- |
| `list_solidity_files(repo_path)` | — (Python puro) | Lista de paths `.sol` |
| `read_solidity_contract(path)` | `llama-v3p3-70b` | JSON con metadata completa del contrato |
| `extract_call_graph(content)` | `llama-v3p3-70b` | JSON con call graph y riesgos de reentrancy |
| `detect_vulnerability_patterns(content)` | `deepseek-r1` | JSON con vulnerabilidades, severidad, confianza |
| `classify_swc(description)` | `llama-v3p3-70b` | SWC ID, CWE, remediación |
| `generate_poc_template(bug, contract, fn)` | `deepseek-r1` | Código Foundry compilable |
| `analyze_functionality_semantics(content, name)` | `deepseek-r1` | JSON con flujo económico, trust model, state transitions |

### 7.2 tools/shell_tools.py — Ejecución e I/O

| Herramienta | Función |
| :-- | :-- |
| `install_scribble_mythril()` | Instala `eth-scribble` vía npm y `mythril` vía pip |
| `install_halmos()` | Instala `halmos` vía `uv tool install` |
| `write_annotated_contract(filename, content)` | Escribe `.sol` anotado en `symbolic/annotated/` |
| `run_scribble_instrument(path)` | Ejecuta `scribble --output-mode files` |
| `run_mythril_analyze(path, depth, timeout)` | Ejecuta `myth analyze --output json` |
| `write_halmos_test(filename, content)` | Escribe test en `symbolic/halmos_tests/` |
| `run_halmos(test_dir, extra_args)` | Ejecuta `halmos --json` con timeout de 600s |
| `read_workspace_file(path)` | Lectura de ficheros workspace/output |
| `write_output_file(path, content)` | Escritura de ficheros de resultado |


***

## 8. Mecanismo HITL — Human-in-the-Loop

El nodo `symbolic_mode_selector_node` es el único punto interactivo del sistema. Utiliza `interrupt()` de LangGraph que:

1. **Pausa el grafo** completamente y serializa todo `BugBountyState` en `bugbounty_checkpoints.db`
2. **Devuelve control** al proceso Python con `{"__interrupt__": [{"value": {...}}]}`
3. **Muestra opciones** al usuario con el panel Rich interactivo
4. El proceso termina. El estado está completamente guardado.
5. El usuario re-ejecuta con `--resume <opción>`
6. LangGraph carga el checkpoint, inyecta `Command(resume="halmos")` y continúa desde exactamente donde paró
```bash
# Primera ejecución — se pausa en Fase 5
python graph.py /contracts --instructions "Target: Vault.sol" --thread audit-1

# Output:
# ⏸ Waiting for Input
# Options: ['scribble', 'halmos', 'skip']
# Resume with:
#   python graph.py /contracts --thread audit-1 --resume halmos

# Reanudación
python graph.py /contracts --thread audit-1 --resume halmos
```


***

## 9. Flujo de Datos Completo

```
Usuario:
  python graph.py ./contracts --instructions "Target: Vault.sol, LiquidationEngine.sol.
  Focus on liquidation. Oracle.sol out of scope." --thread audit-1
          │
          ▼
  BugBountyState { repo_path: "/abs/contracts", target_contracts: ["Vault.sol","LiquidationEngine.sol"] }
          │
          ▼ Fase 1
  workspace/contract_map.md           → 3 contratos, 24 funciones, mapa de herencias
  workspace/functionalities.json      → ["liquidation","vault management","access control"]
          │
          ▼ Selector detecta "liquidat" en instrucciones
  selected_functionality = "liquidation functionality"
          │
          ▼ Fase 2
  workspace/formal_analysis.md        → 8 invariantes + 5 propiedades de seguridad
          │
          ▼ Fase 3
  workspace/threat_model.md           → 11 amenazas: 3 Critical, 4 High, 4 Medium
          │
          ▼ Fase 4
  output/bug_objectives.json          → 11 BugObjective con PoC templates
  output/final_report.md
          │
          ▼ HITL pausa — usuario elige "halmos"
          │
          ▼ Fase 5b
  symbolic/halmos_tests/              → 7 tests check_* generados
  workspace/halmos_results.json       → 3 counterexamples encontrados
          │
          ▼ Fase 6
  output/confirmed_bugs.json          → 3 bugs CONFIRMED con contraejemplos concretos
  output/symbolic_results.md          → Reporte ejecutivo: 3 confirmados, 5 refutados, 3 inconclusive
```


***

## 10. Resiliencia del Sistema

**Ejecución durable**: `SqliteSaver` persiste cada transición. Re-ejecutar con `--thread <mismo-id>` reanuda desde el último nodo completado. No hay coste de LLM en fases ya completadas .

**Sesiones paralelas**: cada `--thread <id>` es un checkpoint completamente independiente. Se pueden auditar múltiples repositorios o funcionalidades simultáneamente.

**Manejo de errores en tools**: todas las herramientas de `shell_tools.py` capturan excepciones y timeouts devolviendo dicts estructurados con `success: false` en lugar de lanzar excepciones que romperían el agente.

**Timeout del LLM**: si `deepseek-r1` excede el tiempo de respuesta en una fase, el checkpoint preserva el estado anterior y la fase puede reintentarse sin perder trabajo anterior.

**LocalShellBackend con timeout controlado**: `run_mythril_analyze` y `run_halmos` tienen timeouts explícitos (120s y 600s respectivamente) para evitar bloqueos indefinidos en ejecución simbólica .

***

## 11. Requisitos del Sistema

```bash
# Python
Python >= 3.11

# Node.js (para Scribble)
Node.js >= 18

# Foundry (para Halmos)
curl -L https://foundry.paradigm.xyz | bash
foundryup

# uv (para Halmos)
curl -LsSf https://astral.sh/uv/install.sh | sh

# Variables .env requeridas
FIREWORKS_API_KEY=fw_...          # https://app.fireworks.ai/api-keys

# Variables .env opcionales
LANGSMITH_API_KEY=lsv2_...        # https://smith.langchain.com
LANGSMITH_TRACING=true
LANGSMITH_PROJECT=bug-bounty
```

```bash
# Dependencias Python (instaladas por setup_bugbounty.sh)
langchain
langchain-core
langchain-fireworks
langgraph
langgraph-checkpoint-sqlite
deepagents
python-dotenv
rich
typer
```


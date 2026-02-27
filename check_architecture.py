import os
import ast
import collections

ROOT = r"d:\CODE_C\kaka-agent\agent"

LAYERS = {
    "interfaces": ["interfaces"],
    "core": ["core", "graphs"],
    "support": ["providers", "tools", "instructions", "mcp", "prompts", "services"],
    "utils": ["utils", "config.py"],
}

def get_layer(path):
    rel = os.path.relpath(path, ROOT)
    parts = rel.split(os.sep)
    if parts[0] in LAYERS["interfaces"]: return "interfaces"
    if parts[0] in LAYERS["core"]: return "core"
    if parts[0] in LAYERS["support"]: return "support"
    if parts[0] in LAYERS["utils"] or parts[0] == "config.py": return "utils"
    return "root"

def get_module_layer(module_name):
    if not module_name.startswith("agent."):
        return "external"
    parts = module_name.split(".")
    if len(parts) < 2: return "root"
    if parts[1] in LAYERS["interfaces"]: return "interfaces"
    if parts[1] in LAYERS["core"]: return "core"
    if parts[1] in LAYERS["support"]: return "support"
    if parts[1] in LAYERS["utils"] or parts[1] == "config": return "utils"
    return "root"

violations = []

for root, _, files in os.walk(ROOT):
    for f in files:
        if not f.endswith(".py"): continue
        path = os.path.join(root, f)
        layer = get_layer(path)
        
        with open(path, "r", encoding="utf-8") as file:
            try:
                tree = ast.parse(file.read(), filename=path)
            except Exception as e:
                print(f"Error parsing {path}: {e}")
                continue
                
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    target_layer = get_module_layer(alias.name)
                    if target_layer == "external" or target_layer == "root": continue
                    # Rule: lower layers cannot import higher layers
                    # interfaces(1) -> core(2) -> support(3) -> utils(4)
                    if layer == "core" and target_layer in ["interfaces"]:
                        violations.append((path, node.lineno, f"Layer {layer} importing from {target_layer} ({alias.name})"))
                    if layer == "support" and target_layer in ["interfaces", "core"]:
                        violations.append((path, node.lineno, f"Layer {layer} importing from {target_layer} ({alias.name})"))
                    if layer == "utils" and target_layer in ["interfaces", "core", "support"]:
                        violations.append((path, node.lineno, f"Layer {layer} importing from {target_layer} ({alias.name})"))
                        
            elif isinstance(node, ast.ImportFrom):
                if not node.module: continue
                target_layer = get_module_layer(node.module)
                if target_layer == "external" or target_layer == "root": continue
                if layer == "core" and target_layer in ["interfaces"]:
                    violations.append((path, node.lineno, f"Layer {layer} importing from {target_layer} ({node.module})"))
                if layer == "support" and target_layer in ["interfaces", "core"]:
                    violations.append((path, node.lineno, f"Layer {layer} importing from {target_layer} ({node.module})"))
                if layer == "utils" and target_layer in ["interfaces", "core", "support"]:
                    violations.append((path, node.lineno, f"Layer {layer} importing from {target_layer} ({node.module})"))

if violations:
    print("Architectural Violations Found:")
    for v in violations:
        print(f"{v[0]}:{v[1]} - {v[2]}")
else:
    print("No architectural violations found.")

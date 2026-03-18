import os
import ast
import collections
from typing import Dict, List, Tuple

ROOT = r"d:\CODE_C\kaka-agent\agent"

# Định nghĩa các layers và sub-layers
LAYERS = {
    "interfaces": ["interfaces"],
    "core": ["core", "graphs"],
    "support": ["providers", "tools", "instructions", "mcp", "prompts", "services"],
    "utils": ["utils", "config.py"],
}

# Sub-layers trong services
SERVICES_SUBLAYERS = {
    "core": ["container", "event_bus", "config_store", "provider"],
    "auth": ["auth", "user_store", "secret_store"],
    "bots": ["bot_manager", "bot_registry", "bot_types"],
    "scheduler": ["scheduler", "scheduler_storage"],
    "other": ["agent_runtime", "memory_service", "pairing"],
}

# Đường dẫn mới cho các modules đã refactor
SERVICES_MODULE_PATHS = {
    "auth": "agent.services.auth.auth",
    "user_store": "agent.services.auth.user_store",
    "bot_manager": "agent.services.bots.bot_manager",
    "bot_registry": "agent.services.bots.bot_registry",
    "bot_types": "agent.services.bots.bot_types",
    "scheduler": "agent.services.scheduler.scheduler",
    "scheduler_storage": "agent.services.scheduler.scheduler_storage",
    "container": "agent.services.core.container",
    "event_bus": "agent.services.core.event_bus",
    "config_store": "agent.services.core.config_store",
    "provider": "agent.services.core.provider",
}

def get_layer(path: str) -> str:
    """Xác định layer của một file path."""
    rel = os.path.relpath(path, ROOT)
    parts = rel.split(os.sep)
    if parts[0] in LAYERS["interfaces"]: return "interfaces"
    if parts[0] in LAYERS["core"]: return "core"
    if parts[0] in LAYERS["support"]: return "support"
    if parts[0] in LAYERS["utils"] or parts[0] == "config.py": return "utils"
    return "root"

def get_module_layer(module_name: str) -> str:
    """Xác định layer của một module import."""
    if not module_name.startswith("agent."):
        return "external"
    parts = module_name.split(".")
    if len(parts) < 2: return "root"
    if parts[1] in LAYERS["interfaces"]: return "interfaces"
    if parts[1] in LAYERS["core"]: return "core"
    if parts[1] in LAYERS["support"]: return "support"
    if parts[1] in LAYERS["utils"] or parts[1] == "config": return "utils"
    return "root"

def get_services_sublayer(module_name: str) -> str:
    """Xác định sub-layer trong services cho một module."""
    if not module_name.startswith("agent.services."):
        return "external"
    parts = module_name.split(".")
    if len(parts) < 3:
        return "services"
    
    # Kiểm tra nếu là sub-module (e.g., agent.services.auth.auth)
    if len(parts) >= 4:
        sublayer = parts[2]  # auth, bots, scheduler, core
        module_base = parts[3]  # actual module name
        if sublayer in ["core", "auth", "bots", "scheduler"]:
            return f"services/{sublayer}"
        return f"services/{sublayer}"
    
    # Nếu là agent.services.xxx (3 parts)
    module_base = parts[2]
    
    for sublayer, modules in SERVICES_SUBLAYERS.items():
        if module_base in modules:
            return f"services/{sublayer}"
    return "services/other"

def check_services_layering(violations: List[Tuple[str, int, str]]) -> None:
    """Kiểm tra vi phạm phân tầng trong services."""
    services_root = os.path.join(ROOT, "services")
    
    if not os.path.exists(services_root):
        return
    
    for root, _, files in os.walk(services_root):
        for f in files:
            if not f.endswith(".py"):
                continue
            
            path = os.path.join(root, f)
            rel_path = os.path.relpath(path, services_root)
            
            # Xác định sub-layer hiện tại
            if rel_path == "__init__.py" or "/" not in rel_path:
                current_sublayer = "services/root"
            else:
                current_sublayer = get_services_sublayer(f"agent.services.{rel_path.replace(os.sep, '.').replace('.py', '')}")
            
            with open(path, "r", encoding="utf-8") as file:
                try:
                    tree = ast.parse(file.read(), filename=path)
                except Exception as e:
                    print(f"Error parsing {path}: {e}")
                    continue
            
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    if not node.module:
                        continue
                    
                    # Kiểm tra import giữa các sub-layers
                    if node.module.startswith("agent.services."):
                        target_sublayer = get_services_sublayer(node.module)
                        
                        # services/core không được import từ services/auth, services/bots, services/scheduler
                        if current_sublayer == "services/core" and target_sublayer in [
                            "services/auth", "services/bots", "services/scheduler"
                        ]:
                            violations.append((
                                path, node.lineno,
                                f"Services core layer importing from {target_sublayer} ({node.module})"
                            ))
                        
                        # services/auth không được import từ services/bots, services/scheduler
                        if current_sublayer == "services/auth" and target_sublayer in [
                            "services/bots", "services/scheduler"
                        ]:
                            violations.append((
                                path, node.lineno,
                                f"Services auth layer importing from {target_sublayer} ({node.module})"
                            ))

def check_tools_dependency_injection(violations: List[Tuple[str, int, str]]) -> None:
    """Kiểm tra tools có import trực tiếp từ services thay vì qua dependency injection."""
    tools_root = os.path.join(ROOT, "tools")
    
    if not os.path.exists(tools_root):
        return
    
    # Các services nên được inject thay vì import trực tiếp
    SERVICES_REQUIRING_DI = [
        "SchedulerService", "BotManager", "AuthService", 
        "PairingService", "ConfigStore", "EventBus"
    ]
    
    for root, _, files in os.walk(tools_root):
        for f in files:
            if not f.endswith(".py"):
                continue
            
            path = os.path.join(root, f)
            
            with open(path, "r", encoding="utf-8") as file:
                try:
                    tree = ast.parse(file.read(), filename=path)
                except Exception as e:
                    print(f"Error parsing {path}: {e}")
                    continue
            
            # Chỉ kiểm tra import ở top-level, bỏ qua import trong hàm (lazy import)
            for node in ast.iter_child_nodes(tree):
                if isinstance(node, ast.ImportFrom):
                    if not node.module:
                        continue
                    
                    # Kiểm tra import trực tiếp từ agent.services
                    if node.module.startswith("agent.services."):
                        for alias in node.names:
                            if alias.name in SERVICES_REQUIRING_DI:
                                violations.append((
                                    path, node.lineno,
                                    f"Tool importing {alias.name} directly from {node.module} - should use dependency injection"
                                ))

def check_architecture() -> List[Tuple[str, int, str]]:
    """Chạy tất cả các kiểm tra kiến trúc."""
    violations = []
    
    # Các file ngoại lệ không áp dụng rule phân tầng
    # - container.py: composition root, nơi duy nhất kết nối tất cả dependencies
    EXCEPTION_FILES = [
        os.path.join(ROOT, "services", "core", "container.py"),
    ]
    
    # Kiểm tra phân tầng cơ bản
    for root, _, files in os.walk(ROOT):
        for f in files:
            if not f.endswith(".py"):
                continue
            path = os.path.join(root, f)
            
            # Bỏ qua các file ngoại lệ
            if path in EXCEPTION_FILES:
                continue
                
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
                        if target_layer == "external" or target_layer == "root":
                            continue
                        # Rule: lower layers cannot import higher layers
                        # interfaces(1) -> core(2) -> support(3) -> utils(4)
                        if layer == "core" and target_layer in ["interfaces"]:
                            violations.append((
                                path, node.lineno,
                                f"Layer {layer} importing from {target_layer} ({alias.name})"
                            ))
                        if layer == "support" and target_layer in ["interfaces", "core"]:
                            violations.append((
                                path, node.lineno,
                                f"Layer {layer} importing from {target_layer} ({alias.name})"
                            ))
                        if layer == "utils" and target_layer in ["interfaces", "core", "support"]:
                            violations.append((
                                path, node.lineno,
                                f"Layer {layer} importing from {target_layer} ({alias.name})"
                            ))

                elif isinstance(node, ast.ImportFrom):
                    if not node.module:
                        continue
                    target_layer = get_module_layer(node.module)
                    if target_layer == "external" or target_layer == "root":
                        continue
                    if layer == "core" and target_layer in ["interfaces"]:
                        violations.append((
                            path, node.lineno,
                            f"Layer {layer} importing from {target_layer} ({node.module})"
                        ))
                    if layer == "support" and target_layer in ["interfaces", "core"]:
                        violations.append((
                            path, node.lineno,
                            f"Layer {layer} importing from {target_layer} ({node.module})"
                        ))
                    if layer == "utils" and target_layer in ["interfaces", "core", "support"]:
                        violations.append((
                            path, node.lineno,
                            f"Layer {layer} importing from {target_layer} ({node.module})"
                        ))
    
    # Kiểm tra thêm các vi phạm đặc thù
    check_services_layering(violations)
    check_tools_dependency_injection(violations)
    
    return violations

if __name__ == "__main__":
    violations = check_architecture()
    
    if violations:
        print("=" * 80)
        print("Architectural Violations Found:")
        print("=" * 80)
        
        # Group violations by type
        core_violations = [v for v in violations if "importing from core" in v[2]]
        di_violations = [v for v in violations if "dependency injection" in v[2]]
        services_violations = [v for v in violations if "Services " in v[2]]
        other_violations = [v for v in violations if v not in core_violations and v not in di_violations and v not in services_violations]
        
        if core_violations:
            print(f"\n📦 Core Layer Violations ({len(core_violations)}):")
            print("-" * 80)
            for v in core_violations:
                print(f"  {v[0]}:{v[1]}")
                print(f"    → {v[2]}")
        
        if di_violations:
            print(f"\n💉 Dependency Injection Violations ({len(di_violations)}):")
            print("-" * 80)
            for v in di_violations:
                print(f"  {v[0]}:{v[1]}")
                print(f"    → {v[2]}")
        
        if services_violations:
            print(f"\n🔧 Services Sub-layer Violations ({len(services_violations)}):")
            print("-" * 80)
            for v in services_violations:
                print(f"  {v[0]}:{v[1]}")
                print(f"    → {v[2]}")
        
        if other_violations:
            print(f"\n⚠️  Other Violations ({len(other_violations)}):")
            print("-" * 80)
            for v in other_violations:
                print(f"  {v[0]}:{v[1]}")
                print(f"    → {v[2]}")
        
        print("\n" + "=" * 80)
        print(f"Total: {len(violations)} violation(s) found")
        print("=" * 80)
    else:
        print("✅ No architectural violations found.")

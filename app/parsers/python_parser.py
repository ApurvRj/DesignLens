from __future__ import annotations

import ast
from typing import Optional

from app.models import EntitySpec, FieldSpec, MethodSpec, RelationshipSpec, Visibility


def _py_visibility(name: str) -> Visibility:
    if name.startswith("__") and not name.endswith("__"):
        return "-"
    if name.startswith("_") and not name.startswith("__"):
        return "#"
    return "+"


def _unparse_type(node: Optional[ast.AST]) -> str:
    if node is None:
        return "Any"
    try:
        return ast.unparse(node)
    except Exception:
        return "Any"


def _extract_type_names(type_str: str, known_classes: set[str]) -> list[str]:
    found: list[str] = []
    for cls_name in known_classes:
        if cls_name in type_str:
            # Avoid partial substring false positives
            import re

            if re.search(rf"\b{re.escape(cls_name)}\b", type_str):
                found.append(cls_name)
    return found


def _infer_value_type(node: ast.AST, known_classes: set[str]) -> str:
    if isinstance(node, ast.Call):
        func_name = _unparse_type(node.func).split(".")[-1]
        if func_name in known_classes:
            return func_name
        return func_name or "Any"
    if isinstance(node, ast.List):
        return "list"
    if isinstance(node, ast.Dict):
        return "dict"
    if isinstance(node, ast.Set):
        return "set"
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool):
            return "bool"
        if isinstance(node.value, int):
            return "int"
        if isinstance(node.value, float):
            return "float"
        if isinstance(node.value, str):
            return "str"
    return "Any"


def _is_abstract_method(fn: ast.FunctionDef) -> bool:
    for dec in fn.decorator_list:
        name = _unparse_type(dec)
        if "abstractmethod" in name:
            return True
    return False


def parse_python_code(code: str) -> tuple[list[EntitySpec], list[RelationshipSpec], list[dict]]:
    """Parse Python source via stdlib `ast` into entities, relationships, and SOLID signals."""
    if len(code) > 50_000:
        raise ValueError("Source code exceeds maximum allowed size (50,000 characters).")
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise ValueError(f"Invalid Python syntax on line {exc.lineno}: {exc.msg}") from exc
    except RecursionError as exc:
        raise ValueError("Python code nesting exceeds safe AST recursion limits.") from exc

    class_nodes = [n for n in tree.body if isinstance(n, ast.ClassDef)]
    known_classes = {c.name for c in class_nodes}

    entities: list[EntitySpec] = []
    relationships: list[RelationshipSpec] = []
    smells: list[dict] = []
    seen_rels: set[tuple[str, str, str]] = set()

    def add_rel(
        source: str,
        target: str,
        rel_type: str,
        label: str = "",
        src_card: str = "",
        tgt_card: str = "",
    ) -> None:
        if source == target:
            return
        key = (source, target, rel_type)
        if key in seen_rels:
            return
        seen_rels.add(key)
        relationships.append(
            RelationshipSpec(
                source=source,
                target=target,
                rel_type=rel_type,  # type: ignore[arg-type]
                label=label,
                source_cardinality=src_card,
                target_cardinality=tgt_card,
            )
        )

    for cls in class_nodes:
        bases = [_unparse_type(b).split(".")[-1] for b in cls.bases]
        is_enum = any(b in ("Enum", "IntEnum", "StrEnum") for b in bases)
        is_protocol = any(b == "Protocol" for b in bases)
        is_abc = any(b in ("ABC", "ABCMeta") for b in bases)

        fields_map: dict[str, FieldSpec] = {}
        methods: list[MethodSpec] = []
        abstract_method_count = 0
        concrete_method_count = 0
        instantiated_classes: set[str] = set()
        method_names_lower: list[str] = []

        for stmt in cls.body:
            if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                fname = stmt.target.id
                ftype = _unparse_type(stmt.annotation)
                fields_map[fname] = FieldSpec(
                    name=fname,
                    type_hint=ftype,
                    visibility=_py_visibility(fname),
                )
            elif isinstance(stmt, ast.Assign):
                for tgt in stmt.targets:
                    if isinstance(tgt, ast.Name):
                        fname = tgt.id
                        ftype = _infer_value_type(stmt.value, known_classes)
                        fields_map[fname] = FieldSpec(
                            name=fname,
                            type_hint=ftype,
                            visibility=_py_visibility(fname),
                        )
            elif isinstance(stmt, ast.FunctionDef):
                is_abs = _is_abstract_method(stmt)
                if is_abs:
                    abstract_method_count += 1
                else:
                    concrete_method_count += 1

                method_names_lower.append(stmt.name.lower())
                params: list[str] = []
                for arg in stmt.args.args:
                    if arg.arg in ("self", "cls"):
                        continue
                    ann = _unparse_type(arg.annotation) if arg.annotation else "Any"
                    params.append(f"{arg.arg}: {ann}" if ann != "Any" else arg.arg)
                    for ref in _extract_type_names(ann, known_classes):
                        if ref not in bases:
                            add_rel(cls.name, ref, "dependency", label="uses")

                ret_type = _unparse_type(stmt.returns) if stmt.returns else "None"
                for ref in _extract_type_names(ret_type, known_classes):
                    if ref not in bases:
                        add_rel(cls.name, ref, "association", label="returns")

                methods.append(
                    MethodSpec(
                        name=stmt.name,
                        params=params,
                        return_type=ret_type,
                        visibility=_py_visibility(stmt.name),
                        is_abstract=is_abs,
                    )
                )

                # Inspect body for self.<field>, direct instantiations, and OCP branching
                if_chain_comparisons = 0
                for sub in ast.walk(stmt):
                    if isinstance(sub, ast.Assign):
                        for t in sub.targets:
                            if (
                                isinstance(t, ast.Attribute)
                                and isinstance(t.value, ast.Name)
                                and t.value.id == "self"
                            ):
                                fname = t.attr
                                ftype = _infer_value_type(sub.value, known_classes)
                                if fname not in fields_map or fields_map[fname].type_hint == "Any":
                                    fields_map[fname] = FieldSpec(
                                        name=fname,
                                        type_hint=ftype,
                                        visibility=_py_visibility(fname),
                                    )
                    elif isinstance(sub, ast.AnnAssign):
                        if (
                            isinstance(sub.target, ast.Attribute)
                            and isinstance(sub.target.value, ast.Name)
                            and sub.target.value.id == "self"
                        ):
                            fname = sub.target.attr
                            ftype = _unparse_type(sub.annotation)
                            fields_map[fname] = FieldSpec(
                                name=fname,
                                type_hint=ftype,
                                visibility=_py_visibility(fname),
                            )
                    elif isinstance(sub, ast.Call):
                        callee = _unparse_type(sub.func).split(".")[-1]
                        if callee in known_classes and callee != cls.name:
                            instantiated_classes.add(callee)
                    elif isinstance(sub, ast.If):
                        # Detect type/mode string branching (OCP smell)
                        test_src = _unparse_type(sub.test).lower()
                        if any(
                            k in test_src
                            for k in ("type", "kind", "mode", "strategy", "isinstance", "payment")
                        ) and ("==" in test_src or "isinstance" in test_src):
                            if_chain_comparisons += 1

                if if_chain_comparisons >= 2:
                    smells.append(
                        {
                            "principle": "OCP",
                            "severity": "high",
                            "target": f"{cls.name}.{stmt.name}",
                            "issue": f"Method `{stmt.name}` switches on type/mode conditions ({if_chain_comparisons} branches), requiring edits whenever a new variant is added.",
                            "fix": f"Extract a Strategy or polymorphic hierarchy so `{cls.name}` delegates variant behavior instead of branching.",
                        }
                    )

        # Determine class kind
        if is_enum:
            kind = "enum"
            stereotype = "enumeration"
        elif is_protocol or (is_abc and abstract_method_count > 0 and concrete_method_count == 0):
            kind = "interface"
            stereotype = "interface"
        elif is_abc or abstract_method_count > 0:
            kind = "abstract"
            stereotype = "abstract"
        else:
            kind = "class"
            stereotype = ""

        # Inheritance / realization
        for base in bases:
            if base in known_classes:
                rel_kind = (
                    "realization"
                    if any(
                        b.name == base and (
                            any("ABC" in _unparse_type(bb) or "Protocol" in _unparse_type(bb) for bb in b.bases)
                        )
                        for b in class_nodes
                    )
                    else "inheritance"
                )
                add_rel(cls.name, base, rel_kind)

        # Composition & aggregation from fields + instantiations
        for f in fields_map.values():
            refs = _extract_type_names(f.type_hint, known_classes)
            is_collection = any(c in f.type_hint.lower() for c in ("list", "set", "dict", "sequence"))
            for ref in refs:
                if ref in instantiated_classes:
                    add_rel(
                        cls.name,
                        ref,
                        "composition",
                        label=f.name,
                        src_card="1",
                        tgt_card="0..*" if is_collection else "1",
                    )
                else:
                    add_rel(
                        cls.name,
                        ref,
                        "aggregation",
                        label=f.name,
                        src_card="1",
                        tgt_card="0..*" if is_collection else "1",
                    )

        for inst in instantiated_classes:
            add_rel(cls.name, inst, "composition", label="creates")

        # Heuristic SOLID checks from AST signals
        concern_buckets = {
            "persistence": ("save", "load", "db", "sql", "postgres", "mongo", "insert", "query", "repo"),
            "notification": ("email", "sms", "notify", "send_", "push", "alert"),
            "reporting": ("pdf", "csv", "report", "export", "print_"),
            "domain": ("park", "book", "calculate", "process", "move", "request", "assign", "pay"),
        }
        matched_concerns = [
            bucket
            for bucket, kws in concern_buckets.items()
            if any(any(kw in m for kw in kws) for m in method_names_lower)
        ]
        if len(matched_concerns) >= 3 or len(methods) >= 8:
            smells.append(
                {
                    "principle": "SRP",
                    "severity": "high",
                    "target": cls.name,
                    "issue": f"`{cls.name}` mixes multiple responsibilities ({', '.join(matched_concerns) or f'{len(methods)} methods'}).",
                    "fix": f"Split `{cls.name}` into focused domain, repository, notification, and reporting collaborators.",
                }
            )

        if kind == "interface" and abstract_method_count >= 5:
            smells.append(
                {
                    "principle": "ISP",
                    "severity": "medium",
                    "target": cls.name,
                    "issue": f"Interface `{cls.name}` declares {abstract_method_count} abstract methods, forcing implementers to depend on unused operations.",
                    "fix": f"Segregate `{cls.name}` into smaller role-specific interfaces.",
                }
            )

        if instantiated_classes and kind == "class":
            concrete_deps = [
                c for c in instantiated_classes
                if any(k in c.lower() for k in ("mysql", "postgres", "smtp", "redis", "http", "file"))
            ]
            if concrete_deps:
                smells.append(
                    {
                        "principle": "DIP",
                        "severity": "high",
                        "target": cls.name,
                        "issue": f"`{cls.name}` directly instantiates concrete infrastructure ({', '.join(sorted(concrete_deps))}).",
                        "fix": f"Inject abstractions/interfaces into `{cls.name}.__init__` instead of hardcoding concrete implementations.",
                    }
                )

        entities.append(
            EntitySpec(
                name=cls.name,
                kind=kind,  # type: ignore[arg-type]
                stereotype=stereotype,
                fields=list(fields_map.values()),
                methods=methods,
                source_origin="ast",
            )
        )

    return entities, relationships, smells

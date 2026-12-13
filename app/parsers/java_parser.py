from __future__ import annotations

import re
from typing import Any

import javalang

from app.models import EntitySpec, FieldSpec, MethodSpec, RelationshipSpec, Visibility


def _java_visibility(modifiers: set[str]) -> Visibility:
    if "private" in modifiers:
        return "-"
    if "protected" in modifiers:
        return "#"
    if "public" in modifiers:
        return "+"
    return "~"


def _format_java_type(type_node: Any) -> str:
    if type_node is None:
        return "void"
    name = getattr(type_node, "name", None) or str(type_node)
    args = getattr(type_node, "arguments", None)
    if args:
        arg_strs = []
        for arg in args:
            inner = getattr(arg, "type", None)
            arg_strs.append(_format_java_type(inner) if inner is not None else "?")
        name = f"{name}<{', '.join(arg_strs)}>"
    dims = getattr(type_node, "dimensions", None)
    if dims:
        name += "[]" * len(dims)
    return name


def _extract_known_refs(type_str: str, known_types: set[str]) -> list[str]:
    refs: list[str] = []
    for t in known_types:
        if re.search(rf"\b{re.escape(t)}\b", type_str):
            refs.append(t)
    return refs


def parse_java_code(code: str) -> tuple[list[EntitySpec], list[RelationshipSpec], list[dict]]:
    """Parse Java source using `javalang` AST into entities, relationships, and SOLID signals."""
    if len(code) > 50_000:
        raise ValueError("Source code exceeds maximum allowed size (50,000 characters).")
    try:
        tree = javalang.parse.parse(code)
    except javalang.parser.JavaSyntaxError as exc:
        desc = getattr(exc, "description", str(exc))
        at = getattr(exc, "at", "")
        raise ValueError(f"Invalid Java syntax ({desc}) near {at}") from exc
    except RecursionError as exc:
        raise ValueError("Java code nesting exceeds safe AST recursion limits.") from exc
    except Exception as exc:
        raise ValueError(f"Failed to parse Java code: {exc}") from exc

    type_decls = list(tree.types or [])
    known_types = {t.name for t in type_decls if hasattr(t, "name")}
    interface_names = {
        t.name for t in type_decls if isinstance(t, javalang.tree.InterfaceDeclaration)
    }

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

    for decl in type_decls:
        modifiers = set(getattr(decl, "modifiers", set()) or set())
        if isinstance(decl, javalang.tree.InterfaceDeclaration):
            kind = "interface"
            stereotype = "interface"
        elif isinstance(decl, javalang.tree.EnumDeclaration):
            kind = "enum"
            stereotype = "enumeration"
        elif "abstract" in modifiers:
            kind = "abstract"
            stereotype = "abstract"
        else:
            kind = "class"
            stereotype = ""

        fields: list[FieldSpec] = []
        methods: list[MethodSpec] = []
        instantiated_types: set[str] = set()
        method_names_lower: list[str] = []

        # Enum constants
        if isinstance(decl, javalang.tree.EnumDeclaration) and decl.body:
            for const in decl.body.constants or []:
                fields.append(FieldSpec(name=const.name, type_hint=decl.name, visibility="+"))

        for field_decl in getattr(decl, "fields", []) or []:
            f_mods = set(field_decl.modifiers or set())
            vis = _java_visibility(f_mods)
            ftype = _format_java_type(field_decl.type)
            is_collection = any(
                c in ftype for c in ("List<", "Set<", "Map<", "Collection<", "[]")
            )
            for declarator in field_decl.declarators:
                fields.append(FieldSpec(name=declarator.name, type_hint=ftype, visibility=vis))
                init = getattr(declarator, "initializer", None)
                if init is not None:
                    for _, node in javalang.ast.walk_tree(init):
                        if isinstance(node, javalang.tree.ClassCreator):
                            cname = _format_java_type(node.type).split("<")[0]
                            if cname in known_types:
                                instantiated_types.add(cname)

                for ref in _extract_known_refs(ftype, known_types):
                    rel = "composition" if ref in instantiated_types else "aggregation"
                    add_rel(
                        decl.name,
                        ref,
                        rel,
                        label=declarator.name,
                        src_card="1",
                        tgt_card="0..*" if is_collection else "1",
                    )

        # Constructors & methods
        all_callables = list(getattr(decl, "constructors", []) or []) + list(
            getattr(decl, "methods", []) or []
        )
        for m in all_callables:
            m_mods = set(m.modifiers or set())
            vis = _java_visibility(m_mods)
            is_abs = (kind == "interface") or ("abstract" in m_mods)
            ret = (
                decl.name
                if isinstance(m, javalang.tree.ConstructorDeclaration)
                else _format_java_type(m.return_type)
            )
            params: list[str] = []
            for p in m.parameters or []:
                ptype = _format_java_type(p.type)
                params.append(f"{p.name}: {ptype}")
                for ref in _extract_known_refs(ptype, known_types):
                    add_rel(decl.name, ref, "dependency", label="uses")

            if not isinstance(m, javalang.tree.ConstructorDeclaration):
                for ref in _extract_known_refs(ret, known_types):
                    add_rel(decl.name, ref, "association", label="returns")

            method_names_lower.append(m.name.lower())
            methods.append(
                MethodSpec(
                    name=m.name,
                    params=params,
                    return_type=ret,
                    visibility=vis,
                    is_abstract=is_abs,
                )
            )

            # Inspect method body for `new Concrete(...)` and OCP if-else chains
            if_count = 0
            for _, sub in javalang.ast.walk_tree(m):
                if isinstance(sub, javalang.tree.ClassCreator):
                    cname = _format_java_type(sub.type).split("<")[0]
                    if cname in known_types and cname != decl.name:
                        instantiated_types.add(cname)
                elif isinstance(sub, javalang.tree.IfStatement):
                    if_count += 1

            if if_count >= 2:
                smells.append(
                    {
                        "principle": "OCP",
                        "severity": "high",
                        "target": f"{decl.name}.{m.name}",
                        "issue": f"Method `{m.name}` contains multi-branch conditional logic ({if_count} `if` statements) that likely requires modification when adding new variants.",
                        "fix": f"Replace conditional branching in `{m.name}` with a Strategy or polymorphic dispatch.",
                    }
                )

        # Inheritance & Realization
        ext = getattr(decl, "extends", None)
        if ext:
            ext_list = ext if isinstance(ext, list) else [ext]
            for base in ext_list:
                bname = _format_java_type(base).split("<")[0]
                if bname in known_types:
                    add_rel(decl.name, bname, "inheritance")

        impls = getattr(decl, "implements", None) or []
        for iface in impls:
            iname = _format_java_type(iface).split("<")[0]
            if iname in known_types:
                add_rel(decl.name, iname, "realization")

        for inst in instantiated_types:
            add_rel(decl.name, inst, "composition", label="creates")

        # Heuristic SOLID checks
        concrete_infra = [
            c
            for c in instantiated_types
            if any(k in c.lower() for k in ("mysql", "postgres", "smtp", "redis", "http", "file"))
        ]
        if concrete_infra:
            smells.append(
                {
                    "principle": "DIP",
                    "severity": "high",
                    "target": decl.name,
                    "issue": f"`{decl.name}` directly instantiates concrete low-level dependencies ({', '.join(sorted(concrete_infra))}).",
                    "fix": f"Depend on interfaces (e.g., Repository / Notifier) and inject them into `{decl.name}` via its constructor.",
                }
            )

        concern_buckets = {
            "persistence": ("save", "load", "db", "sql", "repo", "persist"),
            "notification": ("email", "sms", "notify", "send", "alert"),
            "reporting": ("pdf", "csv", "invoice", "report", "export"),
            "domain": ("process", "charge", "calculate", "book", "park", "execute"),
        }
        matched_concerns = [
            b
            for b, kws in concern_buckets.items()
            if any(any(kw in m for kw in kws) for m in method_names_lower)
        ]
        if len(matched_concerns) >= 3 or len(methods) >= 9:
            smells.append(
                {
                    "principle": "SRP",
                    "severity": "high",
                    "target": decl.name,
                    "issue": f"`{decl.name}` combines multiple concerns ({', '.join(matched_concerns) or f'{len(methods)} methods'}).",
                    "fix": f"Extract dedicated collaborator classes for persistence, notifications, and reporting out of `{decl.name}`.",
                }
            )

        if decl.name in interface_names and len(methods) >= 5:
            smells.append(
                {
                    "principle": "ISP",
                    "severity": "medium",
                    "target": decl.name,
                    "issue": f"Interface `{decl.name}` has {len(methods)} methods and may violate Interface Segregation.",
                    "fix": f"Split `{decl.name}` into cohesive role interfaces.",
                }
            )

        entities.append(
            EntitySpec(
                name=decl.name,
                kind=kind,  # type: ignore[arg-type]
                stereotype=stereotype,
                fields=fields,
                methods=methods,
                source_origin="ast",
            )
        )

    return entities, relationships, smells

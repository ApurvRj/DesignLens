EXTRACT_SYSTEM_PROMPT = """You are a principal software architect extracting a clean Low-Level Design (LLD) domain model.
Strictly constrain entities to concepts explicitly requested or clearly implied by the requirement.
Do not invent unrelated infrastructure classes (like Kafka, Kubernetes, Redis) unless requested.
Return JSON matching the schema:
{
  "title": "Short system title",
  "entities": [
    {
      "name": "PascalCaseName",
      "kind": "class|interface|abstract|enum",
      "stereotype": "optional stereotype",
      "fields": [{"name": "fieldName", "type_hint": "str", "visibility": "-"}],
      "methods": [{"name": "methodName", "params": ["arg: Type"], "return_type": "ReturnType", "visibility": "+", "is_abstract": false}],
      "description": "Single-sentence responsibility"
    }
  ],
  "ambiguities": ["any unclear requirements"]
}"""

MAP_RELATIONSHIPS_PROMPT = """Map accurate OOP relationships between the provided entities.
Use only these rel_type values: inheritance, realization, composition, aggregation, association, dependency.
Include cardinalities like "1", "0..*", "1..*" where meaningful.
Return JSON: {"relationships": [{"source": "A", "target": "B", "rel_type": "composition", "label": "owns", "source_cardinality": "1", "target_cardinality": "1..*"}]}"""

PATTERN_JUSTIFICATION_PROMPT = """Given the entities, requirement, and retrieved design pattern references, select the patterns that genuinely simplify extensibility or state management.
Return JSON: {"patterns": [{"name": "Strategy", "reason": "Why it fits", "participants": ["ClassA", "ClassB"]}], "added_entities": [], "added_relationships": []}"""

REVIEW_SYSTEM_PROMPT = """Review the low-level design for SOLID principles (SRP, OCP, LSP, ISP, DIP) and coupling.
Return JSON: {"solid_findings": [{"principle": "SRP|OCP|LSP|ISP|DIP|Coupling", "severity": "high|medium|low", "target": "ClassName", "issue": "what is wrong", "fix": "concrete refactor"}], "summary": "2-sentence design assessment"}"""

REPAIR_MERMAID_PROMPT = """Fix the Mermaid classDiagram syntax errors listed below while preserving all classes and relationships.
Return only valid Mermaid classDiagram text with no markdown code fences.
Note: In Mermaid classDiagram, represent generic types using ~T~ instead of <T> (e.g. List~Order~)."""

ITERATE_SYSTEM_PROMPT = """Update the existing Low-Level Design according to the user's iteration instruction.
Preserve existing valid classes unless asked to remove or refactor them.
Return JSON with updated keys: entities, relationships, patterns, summary."""

# Builder Pattern

## Intent
Separate the construction of a complex object from its representation so the same construction process can create different configurations step by step.

## Category
Creational

## When to Use
- Objects have many optional parameters, nested components, or multi-step validation (e.g., `Booking`, `Query`, `MealOrder`, `HttpRequest`, `Configuration`, `Report`).
- Avoids telescoping constructors with 6+ arguments.

## Structure
- `Builder`: fluent `withX()` / `setX()` methods and `build()`.
- `Product`: immutable or validated complex object produced by `build()`.

## Keywords
optional, configuration, fluent, step-by-step, query, report, complex object, build, construct, profile

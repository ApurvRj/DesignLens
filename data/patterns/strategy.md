# Strategy Pattern

## Intent
Define a family of algorithms, encapsulate each one behind a common interface, and make them interchangeable at runtime without modifying the context class.

## Category
Behavioral

## When to Use
- Multiple pricing, billing, routing, scoring, sorting, or allocation policies exist (e.g., hourly vs flat parking fee, surge pricing, shortest-path vs least-wait elevator scheduling, split equally vs exact vs percentage).
- Conditional `if/elif/switch` chains select behavior based on a type or mode.
- Algorithms need to vary independently from clients that use them (Open/Closed Principle).

## Structure
- `Strategy` (interface / abstract class): declares the algorithm method.
- `ConcreteStrategyA`, `ConcreteStrategyB`: implement variants of the algorithm.
- `Context`: holds a reference to `Strategy` (`Context o-- Strategy`) and delegates execution to it.

## Keywords
pricing, fee, billing, tariff, scheduling, algorithm, policy, calculation, discount, split, payment, routing, allocation, scoring, rate

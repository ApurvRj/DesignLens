# Singleton Pattern

## Intent
Ensure a class has only one instance across the application and provide a global point of access to it (use sparingly when a single coordinator or registry is genuinely required).

## Category
Creational

## When to Use
- Exactly one central coordinator, configuration registry, connection pool, or lock manager should exist (e.g., `ParkingLot`, `LibraryCatalog`, `ElevatorController`, `RateLimiterRegistry`).
- Avoid turning every service into a Singleton when dependency injection is cleaner.

## Structure
- `Singleton`: private constructor, static `_instance`, static `getInstance()`.

## Keywords
central, coordinator, manager, registry, singleton, global, configuration, pool, catalog, single instance

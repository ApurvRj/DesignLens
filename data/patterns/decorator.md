# Decorator Pattern

## Intent
Attach additional responsibilities or modifiers to an object dynamically by wrapping it in decorator objects sharing the same interface.

## Category
Structural

## When to Use
- Features, toppings, filters, or pricing add-ons can be combined arbitrarily at runtime (e.g., coffee toppings, pizza ingredients, logger/middleware wrappers, stream compression/encryption, notification channels).
- Subclassing every combination would cause a class explosion.

## Structure
- `Component` (interface): base contract.
- `ConcreteComponent`: core object.
- `Decorator`: implements `Component` and wraps a `Component` reference.

## Keywords
topping, addon, wrap, modifier, middleware, filter, layer, logging, caching, pizza, coffee, decorator, compose

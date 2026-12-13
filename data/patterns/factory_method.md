# Factory Method Pattern

## Intent
Define an interface for creating an object, while letting subclasses or a dedicated creator decide which concrete class to instantiate.

## Category
Creational

## When to Use
- A system must instantiate domain subtypes dynamically based on input type, configuration, or request (e.g., creating `Vehicle` / `ParkingSpot`, `Notification`, `PaymentMethod`, `Ticket`, `Account`).
- Object creation logic is scattered in `if/elif` blocks across business classes.
- You want to decouple construction from usage so new product types can be added cleanly.

## Structure
- `Product` (interface / abstract class): common contract for created objects.
- `ConcreteProductA`, `ConcreteProductB`: concrete implementations.
- `Creator` / `Factory`: declares `create(...) -> Product`.

## Keywords
create, instantiate, vehicle, spot, notification, payment, channel, product, subtype, builder, registry, parser, connector

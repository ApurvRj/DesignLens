# Facade Pattern

## Intent
Provide a unified, simplified high-level interface to a set of interfaces in a subsystem, reducing client coupling to internal services.

## Category
Structural

## When to Use
- A client workflow coordinates multiple subsystems (e.g., `BookingFacade` orchestrating SeatLock, Payment, Ticket, and Notification; `CheckoutFacade` coordinating Inventory, Payment, Shipping; `ATMFacade`).

## Structure
- `Facade`: high-level entry point holding references to subsystem services.
- `SubsystemA`, `SubsystemB`, `SubsystemC`: focused single-responsibility components.

## Keywords
orchestrate, coordinate, workflow, checkout, booking, facade, gateway, simplified, subsystem, service

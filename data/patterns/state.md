# State Pattern

## Intent
Allow an object to alter its behavior when its internal state changes, encapsulating each state as a dedicated class instead of sprawling conditional flags.

## Category
Behavioral

## When to Use
- An entity has a clear lifecycle or state machine with distinct transitions and rules per state (e.g., `VendingMachine`: Idle -> HasMoney -> Dispensing; `Order`: Created -> Paid -> Shipped -> Delivered; `Elevator`: Idle -> MovingUp -> MovingDown -> Maintenance; `ATM`: Idle -> CardInserted -> PinVerified -> Dispensing; `Seat`: Available -> Locked -> Booked).
- Methods contain repeated `if state == ...` checks.

## Structure
- `State` (interface): declares state-specific actions.
- `ConcreteStateA`, `ConcreteStateB`: implement behavior and transitions.
- `Context`: delegates operations to current `State` instance.

## Keywords
state, lifecycle, transition, status, vending, elevator, atm, order, workflow, lock, idle, moving, dispensing, session

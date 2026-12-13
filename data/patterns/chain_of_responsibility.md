# Chain of Responsibility Pattern

## Intent
Pass a request along a chain of handlers where each handler decides either to process the request or forward it to the next handler.

## Category
Behavioral

## When to Use
- Multi-step request processing, validation pipelines, middleware, logging levels, or cash dispensing denominations (e.g., ATM 2000 -> 500 -> 100 note dispensers, rate limiter / auth filters, approval workflows).

## Structure
- `Handler` (abstract): holds `nextHandler` and defines `handle(request)`.
- `ConcreteHandler`: handles or delegates to `nextHandler`.

## Keywords
chain, dispenser, denomination, atm, middleware, filter, pipeline, approval, logger, level, handler

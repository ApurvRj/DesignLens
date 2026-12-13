# Command Pattern

## Intent
Encapsulate a request or action as a standalone object, allowing parameterization, queuing, logging, and undo/redo support.

## Category
Behavioral

## When to Use
- Operations need to be queued, scheduled, retried, audited, or undone/redone (e.g., text editor undo/redo, smart home remote control, elevator request queue, chess move history, transaction log).

## Structure
- `Command` (interface): declares `execute()` and optional `undo()`.
- `ConcreteCommand`: binds a receiver and action parameters.
- `Invoker`: triggers commands and optionally keeps history stack.

## Keywords
undo, redo, queue, history, command, action, request, macro, task, job, transaction, move, remote

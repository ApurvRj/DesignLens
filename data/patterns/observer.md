# Observer Pattern

## Intent
Define a one-to-many dependency between objects so that when one object (Subject) changes state, all registered dependents (Observers) are notified automatically.

## Category
Behavioral

## When to Use
- Changes in one entity must trigger updates across decoupled listeners (e.g., seat availability alerts, stock price tickers, order status notifications, elevator arrival displays, auction bids).
- You want event-driven notifications (email, SMS, push, display board) without hardcoding callers inside the core domain entity.

## Structure
- `Observer` (interface): declares `update(event)`.
- `ConcreteObserver`: reacts to notifications.
- `Subject` / `Observable`: maintains observer list and provides `attach()`, `detach()`, `notify()`.

## Keywords
notify, notification, event, subscribe, listener, alert, broadcast, display, status, change, update, auction, feed, stock, webhook

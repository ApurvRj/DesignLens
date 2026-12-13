# Adapter Pattern

## Intent
Convert the interface of an external or legacy class into another interface clients expect, allowing incompatible interfaces to work together.

## Category
Structural

## When to Use
- Integrating third-party payment gateways, SMS providers, storage backends, or legacy APIs behind a clean domain interface (e.g., `StripeAdapter`, `RazorpayAdapter`, `S3StorageAdapter`).

## Structure
- `Target` (interface): domain-expected contract.
- `Adapter`: implements `Target` and delegates to `Adaptee`.
- `Adaptee`: external/incompatible API.

## Keywords
third-party, gateway, external, legacy, integrate, adapter, wrapper, stripe, provider, vendor, api

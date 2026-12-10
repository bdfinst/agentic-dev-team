# Architecture

`shop` has three layers. Dependencies point inward: adapters, then application, then domain.

| Layer | Package | May import |
|---|---|---|
| Domain | `shop/domain` | the standard library only: no database, HTTP or messaging client |
| Application | `shop/application` | `shop.domain`; it declares the ports (protocols) it needs |
| Adapters | `shop/adapters` | `shop.application`, `shop.domain` and infrastructure libraries |

Rules:

1. The domain never imports the application or adapters layer.
2. The application layer reaches infrastructure only through its ports and never imports an adapter.
3. `ordering` and `shipping` are separate bounded contexts. They share only `shop/domain/events.py` and never import each other.
4. Database and HTTP clients are used only inside `shop/adapters`.

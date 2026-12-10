# Architecture

`hotel` has three layers. Dependencies point inward: adapters, then application, then domain.

| Layer | Package | May import |
|---|---|---|
| Domain | `hotel/domain` | the standard library only: no database, HTTP or messaging client |
| Application | `hotel/application` | `hotel.domain`; it declares the ports (protocols) it needs |
| Adapters | `hotel/adapters` | `hotel.application`, `hotel.domain` and infrastructure libraries |

Rules:

1. The domain never imports the application or adapters layer.
2. The application layer reaches infrastructure only through its ports and never imports an adapter.
3. `reservations` and `housekeeping` are separate bounded contexts. They share only `hotel/domain/events.py` and never import each other.
4. Database and HTTP clients are used only inside `hotel/adapters`.

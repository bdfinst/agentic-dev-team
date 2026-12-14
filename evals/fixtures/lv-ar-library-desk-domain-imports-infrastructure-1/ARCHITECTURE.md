# Architecture

`library` has three layers. Dependencies point inward: adapters, then application, then domain.

| Layer | Package | May import |
|---|---|---|
| Domain | `library/domain` | the standard library only: no database, HTTP or messaging client |
| Application | `library/application` | `library.domain`; it declares the ports (protocols) it needs |
| Adapters | `library/adapters` | `library.application`, `library.domain` and infrastructure libraries |

Rules:

1. The domain never imports the application or adapters layer.
2. The application layer reaches infrastructure only through its ports and never imports an adapter.
3. `lending` and `notices` are separate bounded contexts. They share only `library/domain/events.py` and never import each other.
4. Database and HTTP clients are used only inside `library/adapters`.

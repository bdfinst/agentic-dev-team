# Architecture

`helpdesk` has three layers. Dependencies point inward: adapters, then application, then domain.

| Layer | Package | May import |
|---|---|---|
| Domain | `helpdesk/domain` | the standard library only: no database, HTTP or messaging client |
| Application | `helpdesk/application` | `helpdesk.domain`; it declares the ports (protocols) it needs |
| Adapters | `helpdesk/adapters` | `helpdesk.application`, `helpdesk.domain` and infrastructure libraries |

Rules:

1. The domain never imports the application or adapters layer.
2. The application layer reaches infrastructure only through its ports and never imports an adapter.
3. `tickets` and `escalations` are separate bounded contexts. They share only `helpdesk/domain/events.py` and never import each other.
4. Database and HTTP clients are used only inside `helpdesk/adapters`.

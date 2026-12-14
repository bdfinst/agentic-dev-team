# Architecture

`payroll` has three layers. Dependencies point inward: adapters, then application, then domain.

| Layer | Package | May import |
|---|---|---|
| Domain | `payroll/domain` | the standard library only: no database, HTTP or messaging client |
| Application | `payroll/application` | `payroll.domain`; it declares the ports (protocols) it needs |
| Adapters | `payroll/adapters` | `payroll.application`, `payroll.domain` and infrastructure libraries |

Rules:

1. The domain never imports the application or adapters layer.
2. The application layer reaches infrastructure only through its ports and never imports an adapter.
3. `timekeeping` and `payments` are separate bounded contexts. They share only `payroll/domain/events.py` and never import each other.
4. Database and HTTP clients are used only inside `payroll/adapters`.

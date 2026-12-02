# Local type stub overrides

ty resolves modules from this directory before installed packages (`[tool.ty.environment] extra-paths` in `pyproject.toml`).

`django-stubs/` is a partial stub package (`py.typed` contains `partial`): each `.pyi` here replaces the matching module from `django-types`, and every other module still comes from `django-types`.

Each file is a copy of the `django-types` module with a few corrections, listed in a header comment. Prefer fixing a wrong stub here over working around it in code with casts or `ty: ignore`s.

When bumping `django-types`, copy each file again from the new version and reapply the changes listed in its header.

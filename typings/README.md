# Local type stub overrides

ty resolves modules from this directory before installed packages (`[tool.ty.environment] extra-paths` in `pyproject.toml`).

Each directory is a partial stub package (`py.typed` contains `partial`) for an installed stub package: `django-stubs/` (from `django-types`), `rest_framework-stubs/` (from `djangorestframework-types`), `defusedxml-stubs/` and `jwcrypto-stubs/`. Each `.pyi` here replaces the matching module, and every other module still comes from the installed package.

Each file is a copy of the installed module with a few corrections, listed in a header comment together with the version it was copied from. Prefer fixing a wrong stub here over working around it in code with casts or `ty: ignore`s.

When bumping one of these packages, copy each of its files again from the new version and reapply the changes listed in the header.

# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [3.0.0] - 2026-12-23

### Added

- Full type hints across the public API, enforced with mypy's `disallow_untyped_defs`.
- Unit tests for TLS configuration, bind credential handling, decorators, and error handling.
- OpenLDAP integration test suite using Docker Compose (`make test-integration`).
- mypy, expanded ruff rules, coverage configuration, and pre-commit hooks.
- GitHub Actions workflows for linting, pre-commit, CodeQL, and dependency auditing.
- Dependabot configuration for uv, GitHub Actions, and pre-commit.
- A PyPI trusted publishing workflow triggered by version tags.

### Changed

- Minimum supported Python version is now 3.11.
- Minimum supported Flask version is now 3.0.3.
- `LDAP_REQUIRE_CERT` now defaults to `True`, so SSL/TLS certificates are verified by default.
- `LDAP_CERT_PATH` now defaults to `None` and uses the system CA store unless set.
- `LDAP_PORT` now defaults to `636` when `LDAP_SCHEMA` is `"ldaps"`.
- `LDAP_USERS_OBJECT_FILTER` now defaults to `"(objectclass=Person)"`.
- `LDAP_GROUPS_OBJECT_FILTER` now defaults to `"(objectclass=Group)"`.
- `LDAP_GROUP_MEMBER_FILTER` now defaults to `"(&(objectclass=groupOfNames)(member=%s))"`.
- `LDAP_GROUP_MEMBER_FILTER_FIELD` now defaults to `"cn"`.
- TLS options are applied when a connection is initialized instead of during `init_app`.
- Decorators treat a missing `flask.g.user` or `flask.g.ldap_groups` as unauthenticated or unauthorized instead of raising.
- `group_required()` with no groups now denies access instead of raising.
- Dependencies updated, including Flask 3.1.3, Werkzeug 3.1.9, python-ldap 3.4.8, pyasn1 0.6.5, and virtualenv 21.19.0.

### Fixed

- `get_user_groups()` now returns group names as `str` instead of `bytes` when using OpenLDAP.
- `get_object_details()` returns `None` consistently when no matching object is found.
- `LDAPException.error()` always returns a string.
- Removed duplicate OpenLDAP branches in `get_users()` and `get_groups()`.

### Security

- `bind_user()` rejects empty usernames and passwords, preventing anonymous binds from being treated as successful authentication.
- `LDAP_SCHEMA` is validated against `"ldap"`, `"ldaps"`, and `"ldapi"`.
- `LDAP_USE_SSL=True` now requires `LDAP_SCHEMA="ldaps"`, preventing a silently unencrypted connection.
- Empty `group_required()` group lists and missing `flask.g.ldap_groups` values now deny access.
- OpenLDAP group lookups no longer use the overly broad `"*"` filter defaults.

[3.0.0]: https://github.com/alexferl/flask-simpleldap/compare/v2.1.0...v3.0.0

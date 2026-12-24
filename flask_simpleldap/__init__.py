import re
from collections.abc import Callable
from functools import wraps
from typing import Any, ParamSpec

import ldap
from flask import Flask, Response, abort, current_app, g, make_response, redirect, request, url_for
from flask.typing import ResponseReturnValue
from ldap import filter as ldap_filter

__all__ = ["LDAP"]

P = ParamSpec("P")


class LDAPException(RuntimeError):
    message: str

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message

    def __str__(self) -> str:
        return self.message


class LDAP:
    app: Flask | None

    def __init__(self, app: Flask | None = None) -> None:
        self.app = app
        if app is not None:
            self.init_app(app)

    @staticmethod
    def init_app(app: Flask) -> None:
        """Initialize the `app` for use with this :class:`~LDAP`. This is
        called automatically if `app` is passed to :meth:`~LDAP.__init__`.

        Certificate verification is enabled by default for SSL/TLS
        connections (``LDAP_REQUIRE_CERT`` defaults to ``True``).

        :param flask.Flask app: the application to configure for use with
           this :class:`~LDAP`
        """
        app.config.setdefault("LDAP_HOST", "localhost")
        app.config.setdefault("LDAP_SCHEMA", "ldap")
        schema: str = app.config["LDAP_SCHEMA"]
        if schema not in ("ldap", "ldaps", "ldapi"):
            raise LDAPException(f"LDAP_SCHEMA must be one of 'ldap', 'ldaps', or 'ldapi', not {schema!r}")
        app.config.setdefault("LDAP_PORT", 636 if schema == "ldaps" else 389)
        app.config.setdefault("LDAP_SOCKET_PATH", "/")
        app.config.setdefault("LDAP_USERNAME", None)
        app.config.setdefault("LDAP_PASSWORD", None)
        app.config.setdefault("LDAP_TIMEOUT", 10)
        app.config.setdefault("LDAP_USE_SSL", False)
        app.config.setdefault("LDAP_USE_TLS", False)
        app.config.setdefault("LDAP_REQUIRE_CERT", True)
        app.config.setdefault("LDAP_CERT_PATH", None)
        app.config.setdefault("LDAP_BASE_DN", None)
        app.config.setdefault("LDAP_OBJECTS_DN", "distinguishedName")
        app.config.setdefault("LDAP_USER_FIELDS", [])
        app.config.setdefault("LDAP_USER_GROUPS_FIELD", "memberOf")
        app.config.setdefault("LDAP_USER_OBJECT_FILTER", "(&(objectclass=Person)(userPrincipalName=%s))")
        app.config.setdefault("LDAP_USERS_OBJECT_FILTER", "(objectclass=Person)")
        app.config.setdefault("LDAP_GROUP_FIELDS", [])
        app.config.setdefault("LDAP_GROUP_MEMBERS_FIELD", "member")
        app.config.setdefault("LDAP_GROUP_OBJECT_FILTER", "(&(objectclass=Group)(userPrincipalName=%s))")
        app.config.setdefault("LDAP_GROUPS_OBJECT_FILTER", "(objectclass=Group)")
        app.config.setdefault("LDAP_LOGIN_VIEW", "login")
        app.config.setdefault("LDAP_REALM_NAME", "LDAP authentication")
        app.config.setdefault("LDAP_OPENLDAP", False)
        app.config.setdefault("LDAP_GROUP_MEMBER_FILTER", "(&(objectclass=groupOfNames)(member=%s))")
        app.config.setdefault("LDAP_GROUP_MEMBER_FILTER_FIELD", "cn")
        app.config.setdefault("LDAP_CUSTOM_OPTIONS", None)

        if app.config["LDAP_USE_SSL"] and schema != "ldaps":
            raise LDAPException("LDAP_USE_SSL requires LDAP_SCHEMA to be 'ldaps'")

        if app.config["LDAP_BASE_DN"] is None:
            raise LDAPException("LDAP_BASE_DN cannot be None!")

        if schema != "ldapi":
            for option in ["USERNAME", "PASSWORD"]:
                if app.config[f"LDAP_{option}"] is None:
                    raise LDAPException(f"LDAP_{option} cannot be None!")

    @staticmethod
    def _to_str(value: bytes | str) -> str:
        return value.decode("utf-8") if isinstance(value, bytes) else value

    @staticmethod
    def _set_custom_options(conn: Any) -> Any:
        options: dict[int, Any] | None = current_app.config["LDAP_CUSTOM_OPTIONS"]
        if options:
            for k, v in options.items():
                conn.set_option(k, v)
        return conn

    @staticmethod
    def _configure_tls(conn: Any) -> None:
        """Apply the configured certificate verification policy to `conn`."""
        use_tls = bool(
            current_app.config["LDAP_USE_SSL"]
            or current_app.config["LDAP_USE_TLS"]
            or current_app.config["LDAP_SCHEMA"] == "ldaps"
        )
        if not use_tls:
            return

        if current_app.config["LDAP_REQUIRE_CERT"]:
            conn.set_option(ldap.OPT_X_TLS_REQUIRE_CERT, ldap.OPT_X_TLS_DEMAND)
            cert_path: str | None = current_app.config["LDAP_CERT_PATH"]
            if cert_path:
                conn.set_option(ldap.OPT_X_TLS_CACERTFILE, cert_path)
        else:
            conn.set_option(ldap.OPT_X_TLS_REQUIRE_CERT, ldap.OPT_X_TLS_NEVER)

        conn.set_option(ldap.OPT_X_TLS_NEWCTX, 0)

    @property
    def initialize(self) -> Any:
        """Initialize a connection to the LDAP server.

        :return: LDAP connection object.
        """

        try:
            schema: str = current_app.config["LDAP_SCHEMA"]
            if schema == "ldapi":
                uri = f"{schema}://{current_app.config['LDAP_SOCKET_PATH']}"
            else:
                uri = f"{schema}://{current_app.config['LDAP_HOST']}:{current_app.config['LDAP_PORT']}"
            conn = ldap.initialize(uri)
            conn.set_option(ldap.OPT_NETWORK_TIMEOUT, current_app.config["LDAP_TIMEOUT"])
            self._configure_tls(conn)
            conn = self._set_custom_options(conn)
            conn.protocol_version = ldap.VERSION3
            if current_app.config["LDAP_USE_TLS"]:
                conn.start_tls_s()
            return conn
        except ldap.LDAPError as e:
            raise LDAPException(self.error(e.args)) from e

    @property
    def bind(self) -> Any:
        """Attempts to bind to the LDAP server using the credentials of the
        service account.

        :return: Bound LDAP connection object if successful or ``None`` if
            unsuccessful.
        """

        conn = self.initialize
        try:
            conn.simple_bind_s(current_app.config["LDAP_USERNAME"], current_app.config["LDAP_PASSWORD"])
            return conn
        except ldap.LDAPError as e:
            raise LDAPException(self.error(e.args)) from e

    def bind_user(self, username: str, password: str, raise_on_exception: bool = False) -> bool | None:
        """Attempts to bind a user to the LDAP server using the credentials
        supplied.

        .. note::

            Empty usernames and passwords are rejected with ``None``. Many
            LDAP servers treat an empty password as an anonymous bind, so
            accepting them could let any username authenticate.

        :param str username: The username to attempt to bind with.
        :param str password: The password of the username we're attempting to
            bind with.
        :param bool raise_on_exception: If ``True``, raises the underlying
            ldap.LDAPError exception instead of returning ``None`` on failure.
            This allows callers to inspect vendor-specific error details.
            Default: ``False``.
        :return: Returns ``True`` if successful or ``None`` if the credentials
            are invalid or empty.
        """

        if not username or not password:
            return None

        user_dn = self.get_object_details(user=username, dn_only=True)

        if user_dn is None or not isinstance(user_dn, (str, bytes)):
            return None
        try:
            conn = self.initialize
            _user_dn = self._to_str(user_dn)
            conn.simple_bind_s(_user_dn, password)
            return True
        except ldap.LDAPError:
            if raise_on_exception:
                raise
            return None

    def get_users(self, fields: list[str] | None = None, dn_only: bool = False) -> list[Any]:
        """Returns a ``list`` with the users in base dn
        or empty ``list`` if unsuccessful.

        LDAP query setting is ``LDAP_USERS_OBJECT_FILTER``

        :param fields: list of user fields to retrieve.
         if ``None`` or empty, default user fields
         ``LDAP_USER_FIELDS`` is used
        :param bool dn_only: If we should only retrieve the object's
            distinguished name or not. Default: ``False``.
        :type fields: list
        """
        conn = self.bind
        try:
            user_fields: list[str] = fields or current_app.config["LDAP_USER_FIELDS"]
            records = conn.search_s(
                current_app.config["LDAP_BASE_DN"],
                ldap.SCOPE_SUBTREE,
                current_app.config["LDAP_USERS_OBJECT_FILTER"],
                user_fields,
            )
            conn.unbind_s()
            if not records:
                return []
            if dn_only:
                return [record[0] for record in records]
            return [record[1] for record in records]
        except ldap.LDAPError as e:
            raise LDAPException(self.error(e.args)) from e

    def get_object_details(
        self,
        user: str | None = None,
        group: str | None = None,
        query_filter: str | None = None,
        dn_only: bool = False,
    ) -> dict[str, Any] | bytes | str | None:
        """Returns a ``dict`` with the object's (user or group) details.

        :param str user: Username of the user object you want details for.
        :param str group: Name of the group object you want details for.
        :param str query_filter: If included, will be used to query object.
        :param bool dn_only: If we should only retrieve the object's
            distinguished name or not. Default: ``False``.
        """
        query: str | None = None
        fields: list[str] | None = None
        if user is not None:
            if not dn_only:
                fields = current_app.config["LDAP_USER_FIELDS"]
            query_filter = query_filter or current_app.config["LDAP_USER_OBJECT_FILTER"]
            query = ldap_filter.filter_format(query_filter, (user,))
        elif group is not None:
            if not dn_only:
                fields = current_app.config["LDAP_GROUP_FIELDS"]
            query_filter = query_filter or current_app.config["LDAP_GROUP_OBJECT_FILTER"]
            query = ldap_filter.filter_format(query_filter, (group,))
        conn = self.bind
        try:
            records = conn.search_s(current_app.config["LDAP_BASE_DN"], ldap.SCOPE_SUBTREE, query, fields)
            conn.unbind_s()
            result: dict[str, Any] = {}
            if records and records[0][0] is not None and isinstance(records[0][1], dict):
                if dn_only:
                    if current_app.config["LDAP_OPENLDAP"]:
                        return records[0][0]
                    if current_app.config["LDAP_OBJECTS_DN"] in records[0][1]:
                        dn = records[0][1][current_app.config["LDAP_OBJECTS_DN"]]
                        return dn[0]
                for k, v in records[0][1].items():
                    result[k] = v
                return result
        except ldap.LDAPError as e:
            raise LDAPException(self.error(e.args)) from e
        return None

    def get_groups(self, fields: list[str] | None = None, dn_only: bool = False) -> list[Any]:
        """Returns a ``list`` with the groups in base dn
        or an empty``list`` if unsuccessful.

        LDAP query setting is ``LDAP_GROUPS_OBJECT_FILTER``

        :param fields: list of group fields to retrieve.
         if ``None`` or empty, default group fields is used
        :type fields: list
        :param bool dn_only: If we should only retrieve the object's
            distinguished name or not. Default: ``False``.
        """
        conn = self.bind
        try:
            group_fields: list[str] = fields or current_app.config["LDAP_GROUP_FIELDS"]
            records = conn.search_s(
                current_app.config["LDAP_BASE_DN"],
                ldap.SCOPE_SUBTREE,
                current_app.config["LDAP_GROUPS_OBJECT_FILTER"],
                group_fields,
            )
            conn.unbind_s()
            if not records:
                return []
            if dn_only:
                return [record[0] for record in records]
            return [record[1] for record in records]
        except ldap.LDAPError as e:
            raise LDAPException(self.error(e.args)) from e

    def get_user_groups(self, user: str) -> list[str] | None:
        """Returns a ``list`` with the user's groups or ``None`` if
        unsuccessful.

        :param str user: User we want groups for.
        """

        conn = self.bind
        try:
            if current_app.config["LDAP_OPENLDAP"]:
                user_dn = self.get_object_details(user, dn_only=True)
                if user_dn is None or not isinstance(user_dn, (str, bytes)):
                    return None
                fields = [str(current_app.config["LDAP_GROUP_MEMBER_FILTER_FIELD"])]
                records = conn.search_s(
                    current_app.config["LDAP_BASE_DN"],
                    ldap.SCOPE_SUBTREE,
                    ldap_filter.filter_format(
                        current_app.config["LDAP_GROUP_MEMBER_FILTER"],
                        (user_dn,),
                    ),
                    fields,
                )
            else:
                records = conn.search_s(
                    current_app.config["LDAP_BASE_DN"],
                    ldap.SCOPE_SUBTREE,
                    ldap_filter.filter_format(current_app.config["LDAP_USER_OBJECT_FILTER"], (user,)),
                    [current_app.config["LDAP_USER_GROUPS_FIELD"]],
                )

            conn.unbind_s()
            if records:
                if current_app.config["LDAP_OPENLDAP"]:
                    group_member_filter: str = current_app.config["LDAP_GROUP_MEMBER_FILTER_FIELD"]
                    record_list = [record[1] for record in records]
                    record_dicts = [record for record in record_list if isinstance(record, dict)]
                    return [self._to_str(item[group_member_filter][0]) for item in record_dicts]
                user_groups_field: str = current_app.config["LDAP_USER_GROUPS_FIELD"]
                if isinstance(records[0][1], dict) and user_groups_field in records[0][1]:
                    raw_groups = records[0][1][user_groups_field]
                    results = [re.findall(b"(?:cn=|CN=)(.*?),", group)[0] for group in raw_groups]
                    return [self._to_str(result) for result in results]
        except ldap.LDAPError as e:
            raise LDAPException(self.error(e.args)) from e
        return None

    def get_group_members(self, group: str) -> list[str] | None:
        """Returns a ``list`` with the group's members or ``None`` if
        unsuccessful.

        :param str group: Group we want users for.
        """

        conn = self.bind
        try:
            records = conn.search_s(
                current_app.config["LDAP_BASE_DN"],
                ldap.SCOPE_SUBTREE,
                ldap_filter.filter_format(current_app.config["LDAP_GROUP_OBJECT_FILTER"], (group,)),
                [current_app.config["LDAP_GROUP_MEMBERS_FIELD"]],
            )
            conn.unbind_s()
            member_field: str = current_app.config["LDAP_GROUP_MEMBERS_FIELD"]
            if records and isinstance(records[0][1], dict) and member_field in records[0][1]:
                members = records[0][1][member_field]
                return [self._to_str(member) for member in members]
        except ldap.LDAPError as e:
            raise LDAPException(self.error(e.args)) from e
        return None

    @staticmethod
    def error(e: tuple[Any, ...]) -> str:
        entry = e[0]
        if isinstance(entry, dict) and "desc" in entry:
            return str(entry["desc"])
        return str(entry)

    @staticmethod
    def login_required(func: Callable[P, ResponseReturnValue]) -> Callable[P, ResponseReturnValue]:
        """When applied to a view function, any unauthenticated requests will
        be redirected to the view named in LDAP_LOGIN_VIEW. Authenticated
        requests do NOT require membership from a specific group.

        The login view is responsible for asking for credentials, checking
        them, and setting ``flask.g.user`` to the name of the authenticated
        user if the credentials are acceptable.

        :param func: The view function to decorate.
        """

        @wraps(func)
        def wrapped(*args: P.args, **kwargs: P.kwargs) -> ResponseReturnValue:
            if getattr(g, "user", None) is None:
                next_path = request.full_path or request.path
                if next_path == "/?":
                    return redirect(url_for(current_app.config["LDAP_LOGIN_VIEW"]))
                return redirect(url_for(current_app.config["LDAP_LOGIN_VIEW"], next=next_path))
            return func(*args, **kwargs)

        return wrapped

    @staticmethod
    def group_required(
        groups: list[str] | None = None,
    ) -> Callable[[Callable[P, ResponseReturnValue]], Callable[P, ResponseReturnValue]]:
        """When applied to a view function, any unauthenticated requests will
        be redirected to the view named in LDAP_LOGIN_VIEW. Authenticated
        requests are only permitted if they belong to one of the listed groups.

        The login view is responsible for asking for credentials, checking
        them, and setting ``flask.g.user`` to the name of the authenticated
        user and ``flask.g.ldap_groups`` to the authenticated user's groups
        if the credentials are acceptable.

        If ``groups`` is ``None`` or empty, or ``flask.g.ldap_groups`` is not
        set, authenticated requests are denied.

        :param list groups: List of groups that should be able to access the
            view function.
        """
        allowed_groups = groups or []

        def wrapper(func: Callable[P, ResponseReturnValue]) -> Callable[P, ResponseReturnValue]:
            @wraps(func)
            def wrapped(*args: P.args, **kwargs: P.kwargs) -> ResponseReturnValue:
                if getattr(g, "user", None) is None:
                    return redirect(
                        url_for(
                            current_app.config["LDAP_LOGIN_VIEW"],
                            next=request.full_path or request.path,
                        )
                    )
                user_groups = getattr(g, "ldap_groups", None) or []
                if not any(group in user_groups for group in allowed_groups):
                    abort(403)

                return func(*args, **kwargs)

            return wrapped

        return wrapper

    def basic_auth_required(self, func: Callable[P, ResponseReturnValue]) -> Callable[P, ResponseReturnValue]:
        """When applied to a view function, any unauthenticated requests are
        asked to authenticate via HTTP's standard Basic Authentication system.
        Requests with credentials are checked with :meth:`.bind_user()`.

        The user's browser will typically show them the contents of
        LDAP_REALM_NAME as a prompt for which username and password to enter.

        If the request's credentials are accepted by the LDAP server, the
        username is stored in ``flask.g.ldap_username`` and the password in
        ``flask.g.ldap_password``.

        :param func: The view function to decorate.
        """

        def make_auth_required_response() -> Response:
            response = make_response("Unauthorized", 401)
            response.headers["WWW-Authenticate"] = f'Basic realm="{current_app.config["LDAP_REALM_NAME"]}"'
            return response

        @wraps(func)
        def wrapped(*args: P.args, **kwargs: P.kwargs) -> ResponseReturnValue:
            auth = request.authorization
            req_username = auth.username if auth is not None else None
            req_password = auth.password if auth is not None else None
            # Many LDAP servers will grant you anonymous access if you log in
            # with an empty password, even if you supply a non-anonymous user
            # ID. Therefore, only accept non-empty usernames and passwords.
            if not req_username or not req_password:
                current_app.logger.debug("Got a request without auth data")
                return make_auth_required_response()

            if not self.bind_user(req_username, req_password):
                current_app.logger.debug(f"User {req_username!r} gave wrong password")
                return make_auth_required_response()

            g.ldap_username = req_username
            g.ldap_password = req_password

            return func(*args, **kwargs)

        return wrapped

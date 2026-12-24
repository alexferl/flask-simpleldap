import unittest
from typing import Any
from unittest.mock import Mock, PropertyMock, patch

import ldap
from flask import Flask, g

from flask_simpleldap import LDAP, LDAPException


def make_app(**config: Any) -> Flask:
    app = Flask(__name__)
    app.config.update(
        LDAP_BASE_DN="OU=users,dc=example,dc=org",
        LDAP_USERNAME="CN=user,OU=Users,DC=example,DC=org",
        LDAP_PASSWORD="password",
        **config,
    )
    return app


class TestLDAP(unittest.TestCase):
    def test_instantiate(self) -> None:
        app = make_app()
        ldap_instance = LDAP(app)
        self.assertIs(ldap_instance.app, app)

    def test_instantiate_no_dn(self) -> None:
        app = Flask(__name__)
        with self.assertRaisesRegex(LDAPException, "LDAP_BASE_DN cannot be None!"):
            LDAP(app)

    def test_instantiate_no_username(self) -> None:
        app = Flask(__name__)
        app.config["LDAP_BASE_DN"] = "OU=users,dc=example,dc=org"
        with self.assertRaisesRegex(LDAPException, "LDAP_USERNAME cannot be None!"):
            LDAP(app)

    def test_instantiate_no_password(self) -> None:
        app = Flask(__name__)
        app.config["LDAP_BASE_DN"] = "OU=users,dc=example,dc=org"
        app.config["LDAP_USERNAME"] = "CN=user,OU=Users,DC=example,DC=org"
        with self.assertRaisesRegex(LDAPException, "LDAP_PASSWORD cannot be None!"):
            LDAP(app)

    def test_instantiate_invalid_schema(self) -> None:
        app = make_app(LDAP_SCHEMA="http")
        with self.assertRaisesRegex(LDAPException, "LDAP_SCHEMA must be one of"):
            LDAP(app)

    def test_use_ssl_requires_ldaps_schema(self) -> None:
        app = make_app(LDAP_USE_SSL=True)
        with self.assertRaisesRegex(LDAPException, "LDAP_USE_SSL requires LDAP_SCHEMA"):
            LDAP(app)

    def test_exception_message(self) -> None:
        exc = LDAPException("boom")
        self.assertEqual(str(exc), "boom")
        self.assertEqual(exc.args, ("boom",))

    def test_error_description(self) -> None:
        self.assertEqual(LDAP.error(({"desc": "invalid credentials"},)), "invalid credentials")
        self.assertEqual(LDAP.error(("boom",)), "boom")

    def test_secure_defaults(self) -> None:
        app = make_app()
        LDAP(app)
        self.assertIs(app.config["LDAP_REQUIRE_CERT"], True)
        self.assertIsNone(app.config["LDAP_CERT_PATH"])
        self.assertEqual(app.config["LDAP_PORT"], 389)
        self.assertEqual(app.config["LDAP_USERS_OBJECT_FILTER"], "(objectclass=Person)")
        self.assertEqual(app.config["LDAP_GROUPS_OBJECT_FILTER"], "(objectclass=Group)")
        self.assertEqual(app.config["LDAP_GROUP_MEMBER_FILTER"], "(&(objectclass=groupOfNames)(member=%s))")
        self.assertEqual(app.config["LDAP_GROUP_MEMBER_FILTER_FIELD"], "cn")

    def test_default_ports(self) -> None:
        cases = (("ldap", 389), ("ldaps", 636), ("ldapi", 389))
        for schema, expected in cases:
            with self.subTest(schema=schema):
                app = make_app(LDAP_SCHEMA=schema)
                LDAP(app)
                self.assertEqual(app.config["LDAP_PORT"], expected)

    def test_explicit_port_is_preserved(self) -> None:
        app = make_app(LDAP_SCHEMA="ldaps", LDAP_PORT=1636)
        LDAP(app)
        self.assertEqual(app.config["LDAP_PORT"], 1636)

    def test_tls_verification_enabled_by_default(self) -> None:
        app = make_app(LDAP_USE_TLS=True)
        LDAP(app)
        conn = Mock()
        with app.app_context():
            LDAP._configure_tls(conn)
        conn.set_option.assert_any_call(ldap.OPT_X_TLS_REQUIRE_CERT, ldap.OPT_X_TLS_DEMAND)
        conn.set_option.assert_any_call(ldap.OPT_X_TLS_NEWCTX, 0)

    def test_tls_verification_applied_for_ldaps_schema(self) -> None:
        app = make_app(LDAP_SCHEMA="ldaps")
        LDAP(app)
        conn = Mock()
        with app.app_context():
            LDAP._configure_tls(conn)
        conn.set_option.assert_any_call(ldap.OPT_X_TLS_REQUIRE_CERT, ldap.OPT_X_TLS_DEMAND)

    def test_tls_verification_can_be_disabled(self) -> None:
        app = make_app(LDAP_USE_TLS=True, LDAP_REQUIRE_CERT=False)
        LDAP(app)
        conn = Mock()
        with app.app_context():
            LDAP._configure_tls(conn)
        conn.set_option.assert_any_call(ldap.OPT_X_TLS_REQUIRE_CERT, ldap.OPT_X_TLS_NEVER)

    def test_tls_custom_ca_path(self) -> None:
        app = make_app(LDAP_USE_TLS=True, LDAP_CERT_PATH="/tmp/ca.pem")
        LDAP(app)
        conn = Mock()
        with app.app_context():
            LDAP._configure_tls(conn)
        conn.set_option.assert_any_call(ldap.OPT_X_TLS_CACERTFILE, "/tmp/ca.pem")

    def test_tls_options_not_applied_without_tls(self) -> None:
        app = make_app()
        LDAP(app)
        conn = Mock()
        with app.app_context():
            LDAP._configure_tls(conn)
        conn.set_option.assert_not_called()

    def test_bind_user_rejects_empty_credentials(self) -> None:
        ldap_instance = LDAP(make_app())
        self.assertIsNone(ldap_instance.bind_user("user", ""))
        self.assertIsNone(ldap_instance.bind_user("", "password"))
        self.assertIsNone(ldap_instance.bind_user("", ""))

    def test_bind_user_returns_none_when_user_not_found(self) -> None:
        ldap_instance = LDAP(make_app())
        with (
            patch.object(LDAP, "get_object_details", return_value=None) as get_object_details,
            patch.object(LDAP, "initialize", new_callable=PropertyMock) as initialize,
        ):
            self.assertIsNone(ldap_instance.bind_user("user", "password"))
        get_object_details.assert_called_once_with(user="user", dn_only=True)
        initialize.assert_not_called()

    def test_bind_user_success(self) -> None:
        ldap_instance = LDAP(make_app())
        conn = Mock()
        with (
            patch.object(LDAP, "get_object_details", return_value="uid=user,dc=example,dc=org"),
            patch.object(LDAP, "initialize", new_callable=PropertyMock, return_value=conn),
        ):
            self.assertIs(ldap_instance.bind_user("user", "password"), True)
        conn.simple_bind_s.assert_called_once_with("uid=user,dc=example,dc=org", "password")
        conn.unbind_s.assert_called_once_with()

    def test_bind_user_decodes_bytes_dn(self) -> None:
        ldap_instance = LDAP(make_app())
        conn = Mock()
        with (
            patch.object(LDAP, "get_object_details", return_value=b"uid=user,dc=example,dc=org"),
            patch.object(LDAP, "initialize", new_callable=PropertyMock, return_value=conn),
        ):
            self.assertIs(ldap_instance.bind_user("user", "password"), True)
        conn.simple_bind_s.assert_called_once_with("uid=user,dc=example,dc=org", "password")
        conn.unbind_s.assert_called_once_with()

    def test_bind_user_returns_none_on_invalid_credentials(self) -> None:
        ldap_instance = LDAP(make_app())
        conn = Mock()
        conn.simple_bind_s.side_effect = ldap.LDAPError("invalid credentials")
        with (
            patch.object(LDAP, "get_object_details", return_value="uid=user,dc=example,dc=org"),
            patch.object(LDAP, "initialize", new_callable=PropertyMock, return_value=conn),
        ):
            self.assertIsNone(ldap_instance.bind_user("user", "password"))
        conn.unbind_s.assert_called_once_with()

    def test_bind_user_can_raise_on_exception(self) -> None:
        ldap_instance = LDAP(make_app())
        conn = Mock()
        conn.simple_bind_s.side_effect = ldap.LDAPError("invalid credentials")
        with (
            patch.object(LDAP, "get_object_details", return_value="uid=user,dc=example,dc=org"),
            patch.object(LDAP, "initialize", new_callable=PropertyMock, return_value=conn),
            self.assertRaises(ldap.LDAPError),
        ):
            ldap_instance.bind_user("user", "password", raise_on_exception=True)
        conn.unbind_s.assert_called_once_with()

    def test_get_user_groups_returns_none_when_user_not_found(self) -> None:
        app = make_app(LDAP_OPENLDAP=True)
        ldap_instance = LDAP(app)
        with (
            app.app_context(),
            patch.object(LDAP, "get_object_details", return_value=None),
            patch.object(LDAP, "bind", new_callable=PropertyMock) as bind,
        ):
            self.assertIsNone(ldap_instance.get_user_groups("user"))
        bind.assert_not_called()

    def test_login_required_redirects_missing_user(self) -> None:
        app = make_app()
        ldap_instance = LDAP(app)

        @app.route("/login")
        def login() -> str:
            return "login"

        @app.route("/")
        @ldap_instance.login_required
        def index() -> str:
            return "index"

        with app.test_client() as client:
            response = client.get("/")

        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers["Location"])

    def test_login_required_allows_authenticated_user(self) -> None:
        app = make_app()
        ldap_instance = LDAP(app)

        @app.before_request
        def load_user() -> None:
            g.user = "alice"

        @app.route("/")
        @ldap_instance.login_required
        def index() -> str:
            return "index"

        with app.test_client() as client:
            response = client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_data(as_text=True), "index")

    def test_group_required_redirects_missing_user(self) -> None:
        app = make_app()
        ldap_instance = LDAP(app)

        @app.route("/login")
        def login() -> str:
            return "login"

        @app.route("/group")
        @ldap_instance.group_required(groups=["admins"])
        def group() -> str:
            return "group"

        with app.test_client() as client:
            response = client.get("/group")

        self.assertEqual(response.status_code, 302)

    def test_group_required_denies_missing_groups(self) -> None:
        app = make_app()
        ldap_instance = LDAP(app)

        @app.before_request
        def load_user() -> None:
            g.user = "alice"

        @app.route("/group")
        @ldap_instance.group_required(groups=["admins"])
        def group() -> str:
            return "group"

        with app.test_client() as client:
            response = client.get("/group")

        self.assertEqual(response.status_code, 403)

    def test_group_required_allows_member(self) -> None:
        app = make_app()
        ldap_instance = LDAP(app)

        @app.before_request
        def load_user() -> None:
            g.user = "alice"
            g.ldap_groups = ["admins"]

        @app.route("/group")
        @ldap_instance.group_required(groups=["admins"])
        def group() -> str:
            return "group"

        with app.test_client() as client:
            response = client.get("/group")

        self.assertEqual(response.status_code, 200)

    def test_group_required_without_groups_denies(self) -> None:
        app = make_app()
        ldap_instance = LDAP(app)

        @app.before_request
        def load_user() -> None:
            g.user = "alice"
            g.ldap_groups = ["admins"]

        @app.route("/group")
        @ldap_instance.group_required()
        def group() -> str:
            return "group"

        with app.test_client() as client:
            response = client.get("/group")

        self.assertEqual(response.status_code, 403)

    def test_basic_auth_required_rejects_missing_credentials(self) -> None:
        app = make_app()
        ldap_instance = LDAP(app)

        @app.route("/basic")
        @ldap_instance.basic_auth_required
        def basic() -> str:
            return f"{g.ldap_username}:{g.ldap_password}"

        with app.test_client() as client:
            response = client.get("/basic")

        self.assertEqual(response.status_code, 401)
        self.assertIn("WWW-Authenticate", response.headers)

    def test_basic_auth_required_rejects_empty_password(self) -> None:
        app = make_app()
        ldap_instance = LDAP(app)

        @app.route("/basic")
        @ldap_instance.basic_auth_required
        def basic() -> str:
            return "basic"

        with app.test_client() as client:
            response = client.get("/basic", headers={"Authorization": "Basic dXNlcjo="})

        self.assertEqual(response.status_code, 401)

    def test_basic_auth_required_accepts_valid_credentials(self) -> None:
        app = make_app()
        ldap_instance = LDAP(app)

        @app.route("/basic")
        @ldap_instance.basic_auth_required
        def basic() -> str:
            return f"{g.ldap_username}:{g.ldap_password}"

        with (
            patch.object(LDAP, "bind_user", return_value=True) as bind_user,
            app.test_client() as client,
        ):
            response = client.get("/basic", headers={"Authorization": "Basic dXNlcjpwYXNz"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_data(as_text=True), "user:pass")
        bind_user.assert_called_once_with("user", "pass")


if __name__ == "__main__":
    unittest.main()

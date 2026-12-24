import os
import unittest
from typing import Any, cast

from flask import Flask

from flask_simpleldap import LDAP

TEST_SERVER = os.environ.get("LDAP_TEST_SERVER") == "1"
HOST = os.environ.get("LDAP_TEST_HOST", "127.0.0.1")
PORT = int(os.environ.get("LDAP_TEST_PORT", "1389"))

BASE_DN = "dc=example,dc=org"
ADMIN_DN = f"cn=admin,{BASE_DN}"
ADMIN_PASSWORD = os.environ.get("LDAP_TEST_ADMIN_PASSWORD", "")
ALICE_DN = f"uid=alice,ou=users,{BASE_DN}"
BOB_DN = f"uid=bob,ou=users,{BASE_DN}"
ALICE_PASSWORD = "alice-test-password"
BOB_PASSWORD = "bob-test-password"


@unittest.skipUnless(
    TEST_SERVER and ADMIN_PASSWORD,
    "LDAP_TEST_SERVER and LDAP_TEST_ADMIN_PASSWORD are not set",
)
class TestLDAPIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self.app = Flask(__name__)
        self.app.config.update(
            LDAP_HOST=HOST,
            LDAP_PORT=PORT,
            LDAP_BASE_DN=BASE_DN,
            LDAP_USERNAME=ADMIN_DN,
            LDAP_PASSWORD=ADMIN_PASSWORD,
            LDAP_OPENLDAP=True,
            LDAP_OBJECTS_DN="dn",
            LDAP_USER_OBJECT_FILTER="(&(objectclass=inetOrgPerson)(uid=%s))",
            LDAP_USERS_OBJECT_FILTER="(objectclass=inetOrgPerson)",
            LDAP_USER_FIELDS=["cn", "uid", "mail"],
            LDAP_GROUP_OBJECT_FILTER="(&(objectclass=groupOfNames)(cn=%s))",
            LDAP_GROUPS_OBJECT_FILTER="(objectclass=groupOfNames)",
            LDAP_GROUP_FIELDS=["cn", "description"],
            LDAP_GROUP_MEMBERS_FIELD="member",
        )
        self.ldap = LDAP(self.app)

    def test_bind(self) -> None:
        with self.app.app_context():
            conn = self.ldap.bind
            self.assertIsNotNone(conn)
            conn.unbind_s()

    def test_bind_user_valid(self) -> None:
        with self.app.app_context():
            self.assertIs(self.ldap.bind_user("alice", ALICE_PASSWORD), True)

    def test_bind_user_valid_second_user(self) -> None:
        with self.app.app_context():
            self.assertIs(self.ldap.bind_user("bob", BOB_PASSWORD), True)

    def test_bind_user_invalid_password(self) -> None:
        with self.app.app_context():
            self.assertIsNone(self.ldap.bind_user("alice", "wrong"))

    def test_bind_user_unknown_user(self) -> None:
        with self.app.app_context():
            self.assertIsNone(self.ldap.bind_user("nobody", "password"))

    def test_bind_user_empty_password(self) -> None:
        with self.app.app_context():
            self.assertIsNone(self.ldap.bind_user("alice", ""))

    def test_get_users(self) -> None:
        with self.app.app_context():
            users = self.ldap.get_users()
        uids = {user["uid"][0].decode("utf-8") for user in users}
        self.assertEqual(uids, {"alice", "bob"})

    def test_get_object_details(self) -> None:
        with self.app.app_context():
            result = self.ldap.get_object_details(user="alice")
        self.assertIsInstance(result, dict)
        details = cast(dict[str, Any], result)
        self.assertEqual(details["uid"][0], b"alice")
        self.assertEqual(details["cn"][0], b"Alice")

    def test_get_object_details_unknown_user(self) -> None:
        with self.app.app_context():
            self.assertIsNone(self.ldap.get_object_details(user="nobody"))

    def test_get_object_dn(self) -> None:
        with self.app.app_context():
            dn = self.ldap.get_object_details(user="alice", dn_only=True)
        self.assertEqual(dn, ALICE_DN)

    def test_get_groups(self) -> None:
        with self.app.app_context():
            groups = self.ldap.get_groups()
        names = {group["cn"][0].decode("utf-8") for group in groups}
        self.assertEqual(names, {"admins", "developers"})

    def test_get_user_groups(self) -> None:
        with self.app.app_context():
            groups = self.ldap.get_user_groups("alice")
        self.assertEqual(set(groups or []), {"admins", "developers"})

    def test_get_user_groups_unknown_user(self) -> None:
        with self.app.app_context():
            self.assertIsNone(self.ldap.get_user_groups("nobody"))

    def test_get_group_members(self) -> None:
        with self.app.app_context():
            members = self.ldap.get_group_members("developers")
        self.assertEqual(set(members or []), {ALICE_DN, BOB_DN})


if __name__ == "__main__":
    unittest.main()

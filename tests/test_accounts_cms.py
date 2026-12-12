import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('gen_accounts_cms', Path(__file__).resolve().parents[1] / 'teacher-tools/gen_accounts.py')
accounts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(accounts)


class Contest:
    pass


class Group:
    id = 1


class User:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
        self.password = lambda: None
        self.id = None


class Participation:
    def __init__(self, user, contest, group):
        self.user = user
        self.contest = contest
        self.group = group
        self.password = None


class Session:
    def __init__(self):
        self.contest = types.SimpleNamespace(main_group=Group(), description='Contest')
        self.users = {}
        self.parts = {}
        self.next_id = 1
        self.commits = 0

    def query(self, kind):
        session = self
        class Query:
            def get(self, value):
                return session.contest

            def filter_by(self, **kwargs):
                self.filters = kwargs
                return self

            def order_by(self, *args):
                return self

            def first(self):
                return session.contest.main_group

            def one_or_none(self):
                if kind is User:
                    return session.users.get(self.filters['username'])
                if kind is Participation:
                    return session.parts.get(self.filters['user_id'])
                raise AssertionError('Unexpected query')
        return Query()

    def add(self, item):
        if isinstance(item, User):
            # Simulate the CMS callable default and reject it before any flush.
            assert isinstance(item.password, str) and item.password.startswith('hash:')
            item.id = self.next_id
            self.next_id += 1
            self.users[item.username] = item
        elif isinstance(item, Participation):
            self.parts[item.user.id] = item
        else:
            raise AssertionError('Unexpected object')

    def flush(self):
        for user in self.users.values():
            assert isinstance(user.password, str)

    def commit(self):
        self.flush()
        self.commits += 1


class AccountImportTest(unittest.TestCase):
    def test_new_and_existing_password_and_names(self):
        session = Session()
        class Context:
            def __enter__(self): return session
            def __exit__(self, *args): pass
        cms = types.ModuleType('cms')
        db = types.ModuleType('cms.db')
        db.SessionGen, db.Contest, db.Group, db.User, db.Participation = Context, Contest, Group, User, Participation
        crypto = types.ModuleType('cmscommon.crypto')
        crypto.hash_password = lambda value: 'hash:' + value
        common = types.ModuleType('cmscommon')
        with patch.dict(sys.modules, {'cms': cms, 'cms.db': db, 'cmscommon': common, 'cmscommon.crypto': crypto}):
            rows = [{'username': 'TS01', 'name': 'Nguy\u1ec5n V\u0103n Thi An',
                     'first_name': 'Nguy\u1ec5n V\u0103n', 'last_name': 'Thi An', 'password': 'first'}]
            accounts.save_cms(rows, 1)
            user = session.users['TS01']
            self.assertEqual((user.first_name, user.last_name), ('Nguy\u1ec5n V\u0103n', 'Thi An'))
            self.assertEqual(user.password, 'hash:first')
            session.parts[user.id].password = 'old-contest-password'
            rows[0].update(first_name='Le', last_name='Binh', password='second')
            accounts.save_cms(rows, 1)
            self.assertIs(session.users['TS01'], user)
            self.assertEqual((user.first_name, user.last_name, user.password), ('Le', 'Binh', 'hash:second'))
            self.assertIsNone(session.parts[user.id].password)
            self.assertEqual(len(session.users), 1)
            self.assertEqual(len(session.parts), 1)
            self.assertEqual(session.commits, 2)


if __name__ == '__main__':
    unittest.main()

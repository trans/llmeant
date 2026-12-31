"""A realization of the user directory specification, kept in SQLite.

    python3 -m llment conform examples/user-directory.md examples/realizations/user_directory.py

The directory is a table. That no two users share an identity is the table's
primary key, and `register` learns that an identity is taken from the
database refusing the row. `abstract` reads the table back as the list of
users the specification speaks of.

Nothing here imports the checker. `REALIZES`, at the end, says which name
each piece answers to.
"""
import sqlite3


class Rejected(Exception):
    def __init__(self, *failed):
        super().__init__(", ".join(failed))
        self.failed = failed


class Directory:
    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute(
            "create table users (tenant text, id integer, age integer, primary key (tenant, id))")

    @classmethod
    def represent(cls, value):
        directory = cls()
        with directory.db:
            directory.db.executemany("insert into users values (:tenant, :id, :age)", value)
        return directory

    def abstract(self):
        rows = self.db.execute("select tenant, id, age from users")
        return [{"tenant": tenant, "id": id, "age": age} for tenant, id, age in rows]

    def find(self, who):
        return self.db.execute(
            "select tenant, id, age from users where tenant = :tenant and id = :id", who).fetchone()


def register(directory, user):
    try:
        with directory.db:
            directory.db.execute("insert into users values (:tenant, :id, :age)", user)
    except sqlite3.IntegrityError:
        raise Rejected("new")


def set_age(directory, who, age):
    failed = []
    if directory.find(who) is None:
        failed.append("known")
    if age is not None and age > 150:
        failed.append("plausible")
    if failed:
        raise Rejected(*failed)
    with directory.db:
        directory.db.execute(
            "update users set age = :age where tenant = :tenant and id = :id", dict(who, age=age))


def remove(directory, who):
    with directory.db:
        gone = directory.db.execute(
            "delete from users where tenant = :tenant and id = :id", who).rowcount
    if not gone:
        raise Rejected("known")


def load_user(directory, who, report):
    row = directory.find(who)
    if row is None:
        raise Rejected("known")
    tenant, id, age = row
    if age is not None and age > 120:
        report("unusually_high_age")
    return {"tenant": tenant, "id": id, "age": age}


REALIZES = {
    "UserDirectory": Directory,
    "UserDirectory.empty": Directory,
    "UserDirectory.register": register,
    "UserDirectory.set_age": set_age,
    "UserDirectory.remove": remove,
    "load_user": load_user,
}

"""Declarative base shared by every ORM model in the project.

A single Base + a fixed naming convention means Alembic autogenerate produces
stable, predictable constraint/index names instead of driver-dependent ones —
required for `alembic upgrade head` to be reproducible across PostgreSQL
(production) and the SQLite test database.
"""
from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)

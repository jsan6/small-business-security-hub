"""The newest row of each: the last report of every computer, the last self-check of every phone.

One question to the database for all of them. Asking once per computer is fine for three, and
took over 600 questions for the bell of a workspace with 100 computers and 100 phones.
"""

from collections.abc import Iterable

from sqlalchemy import func, select
from sqlalchemy.orm import Session


def columns_of_each(db: Session, belongs_to, *when, columns) -> dict[int, tuple]:
    """{device id: just these columns of its newest row}, for when the rest isn't needed."""
    model = belongs_to.class_
    place = func.row_number().over(
        partition_by=belongs_to, order_by=[*(column.desc() for column in when), model.id.desc()]).label("place")
    ranked = select(belongs_to, *columns, place).subquery()
    return {row[0]: tuple(row[1:-1]) for row in db.execute(select(ranked).where(ranked.c.place == 1))}


def of_each(db: Session, belongs_to, *when, only: Iterable[int] | None = None) -> dict[int, object]:
    """{device id: its newest row}. Without rows, it isn't in there.

    belongs_to: the column that says whose row it is, like models.DeviceReport.device_id.
    when: what makes one newer, before the row's own number.
    only: just these, to leave the others alone.
    """
    model = belongs_to.class_
    place = func.row_number().over(
        partition_by=belongs_to, order_by=[*(column.desc() for column in when), model.id.desc()]).label("place")
    ranked = select(model.id, place)
    if only is not None:
        ranked = ranked.where(belongs_to.in_(list(only)))
    ranked = ranked.subquery()
    rows = db.scalars(select(model).join(ranked, ranked.c.id == model.id).where(ranked.c.place == 1))
    return {getattr(row, belongs_to.key): row for row in rows}

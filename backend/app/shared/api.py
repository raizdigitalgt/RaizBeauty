from typing import Annotated

from fastapi import HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Page:
    def __init__(
        self,
        page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
        size: Annotated[int, Query(ge=1, le=100)] = 25,
    ):
        self.page = page
        self.size = size

    def run(self, db, query, view):
        total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
        rows = db.scalars(query.offset((self.page - 1) * self.size).limit(self.size))
        return {
            "items": [view(row) for row in rows],
            "total": total,
            "page": self.page,
            "size": self.size,
        }


def required(row):
    if row is None:
        raise HTTPException(404, "No se encontró el registro.")
    return row

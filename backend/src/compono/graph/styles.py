"""The CSS declarations available through an element's visual style controls."""

from typing import Annotated, Literal, cast

from pydantic import BaseModel, Field

type Pixels = Annotated[int, Field(strict=True, ge=0, le=4096)]
type Color = Annotated[str, Field(pattern=r"^(#[0-9a-fA-F]{6}|transparent)$")]


class ElementStyle(BaseModel):
    display: Literal["block", "inline-block", "flex", "inline-flex"] | None = None
    flexDirection: Literal["row", "column"] | None = None
    alignItems: Literal["start", "center", "end", "stretch"] | None = None
    justifyContent: Literal["start", "center", "end", "space-between"] | None = None
    width: Pixels | None = None
    maxWidth: Pixels | None = None
    height: Pixels | None = None
    gap: Pixels | None = None
    padding: Pixels | None = None
    margin: Pixels | None = None
    backgroundColor: Color | None = None
    color: Color | None = None
    borderWidth: Pixels | None = None
    borderRadius: Pixels | None = None
    borderColor: Color | None = None
    fontSize: Pixels | None = None
    fontWeight: Literal["400", "500", "600", "700"] | None = None
    textAlign: Literal["left", "center", "right"] | None = None

    def declarations(self) -> tuple[tuple[str, str], ...]:
        style = cast(dict[str, int | str], self.model_dump(exclude_none=True))
        if self.borderWidth is not None:
            style["borderStyle"] = "solid"
        return tuple(
            (name, f"{value}px" if isinstance(value, int) else str(value))
            for name, value in style.items()
        )

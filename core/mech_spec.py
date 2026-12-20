"""Closed structured-output contract. All placement coordinates use mm, assembly-centred XYZ."""
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field

Mm = Annotated[float, Field(gt=0.0, le=2000, allow_inf_nan=False)]
Position = Annotated[list[Annotated[float, Field(ge=-2000, le=2000, allow_inf_nan=False)]],
                     Field(min_length=3, max_length=3)]
Dimensions = Annotated[list[Mm], Field(min_length=3, max_length=3)]


class Spec(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Part(Spec):
    refdes: str
    pos_mm: Position | None = None
    footprint_mm: list[Mm] = Field(default_factory=list, max_length=2)
    height_mm: Mm | None = None


class Board(Spec):
    source: Literal["ir", "kicad_pcb"]
    outline_mm: list[Mm] = Field(default_factory=list, max_length=2)
    thickness_mm: Mm | None = None
    pos_mm: Position | None = None
    parts: list[Part] = Field(default_factory=list, max_length=100)


class Battery(Spec):
    kind: Literal["pouch", "cylindrical"]
    dims_mm: Dimensions | None = None
    pos_mm: Position | None = None
    bay_mm: Dimensions | None = None


class Aperture(Spec):
    id: str
    pos_mm: Position | None = None
    axis: Literal["x", "y", "z"]
    diameter_mm: Mm | None = None


class Button(Aperture):
    switch_refdes: str
    actuator_mm: Position | None = None


class Electrode(Spec):
    material_id: str
    dims_mm: Dimensions | None = None
    pos_mm: Position | None = None


class Post(Spec):
    pos_mm: Position
    diameter_mm: Mm
    height_mm: Mm
    bore_mm: Mm | None = None


class MechSpecLLM(Spec):
    form: Literal["handheld_shell", "cylindrical_handpiece", "wearable_patch"]
    envelope_mm: Dimensions | None = None
    process: Literal["fdm", "sla", "cnc", "injection"]
    material_id: str
    wall_mm: Mm | None = None
    parting: Literal["top_bottom", "front_back"] = "top_bottom"
    pcb: Board | None = None
    battery: Battery | None = None
    buttons: list[Button] = Field(default_factory=list, max_length=12)
    windows: list[Aperture] = Field(default_factory=list, max_length=12)
    electrodes: list[Electrode] = Field(default_factory=list, max_length=12)
    bosses: list[Post] = Field(default_factory=list, max_length=12)
    supports: list[Post] = Field(default_factory=list, max_length=12)
    fasteners: Literal["m2", "m2_5", "snap"] | None = None
    draft_deg: float | None = Field(default=None, ge=0, le=90, allow_inf_nan=False)
    overhang_deg: float | None = Field(default=None, ge=0, le=90, allow_inf_nan=False)
    needs: list[str] = Field(default_factory=list, max_length=40)

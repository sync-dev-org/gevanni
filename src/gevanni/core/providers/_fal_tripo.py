"""Parameters for Tripo H3.5 on fal."""

from __future__ import annotations

from typing import Annotated, ClassVar, Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._fal_models import FalModel

TripoH35FaceLimit = Annotated[int, Field(ge=1000, le=5_000_000)]


class TripoH35Config(FalModel):
    output_modalities = ("3d",)
    seed_field = "model_seed"

    geometry_quality: Literal["standard", "detailed"] = Field(
        default="standard", description="Geometry detail level."
    )
    face_limit: TripoH35FaceLimit | None = Field(
        default_factory=lambda: None,
        description="Maximum mesh faces: up to 2,000,000 for standard geometry or 5,000,000 "
        "for detailed geometry. Omit to let the model choose.",
    )
    model_seed: int | None = Field(
        default_factory=lambda: None, description="Seed for geometry generation."
    )
    texture: bool = Field(default=True, description="Generate textures for the model.")
    pbr: bool = Field(
        default=True,
        description="Generate physically based rendering materials. This also enables texture.",
    )
    texture_quality: Literal["standard", "detailed", "extreme"] = Field(
        default="standard",
        description="Texture detail level. Extreme produces 8K textures.",
    )
    texture_seed: int | None = Field(
        default_factory=lambda: None, description="Seed for texture generation."
    )
    auto_size: bool = Field(default=False, description="Scale the model to real-world meters.")
    upscale: bool = Field(
        default=False,
        description="Upscale the input images or the text-to-3D concept image before meshing.",
    )
    enable_safety_checker: bool = Field(
        default=True, description="Disabling safety checks requires account authorization."
    )

    @model_validator(mode="after")
    def validate_face_limit(self) -> Self:
        if (
            self.geometry_quality == "standard"
            and self.face_limit is not None
            and self.face_limit > 2_000_000
        ):
            raise FieldRuleError(
                '{0} exceeds 2,000,000 for {1} "standard". Lower {0} to at most '
                '2,000,000, or set {1} to "detailed".',
                "face_limit",
                "geometry_quality",
            )
        return self


class TripoH35TextTo3dConfig(TripoH35Config):
    app_id: ClassVar[str] = "tripo3d/h3.5/text-to-3d"
    prompt: str = Field(
        max_length=1024,
        description="Describe the 3D object to generate.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    negative_prompt: str | None = Field(
        default_factory=lambda: None,
        max_length=255,
        description="Describe features to avoid.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_seed: int | None = Field(
        default_factory=lambda: None, description="Seed for the intermediate concept image."
    )


class TripoH35ImageConfig(TripoH35Config):
    orientation: Literal["default", "align_image"] = Field(
        default="default",
        description="Align the model to the input image or use its own orientation.",
    )
    texture_alignment: Literal["original_image", "geometry"] = Field(
        default="original_image",
        description="Align the texture to the input image or the geometry.",
    )


class TripoH35ImageTo3dConfig(TripoH35ImageConfig):
    app_id: ClassVar[str] = "tripo3d/h3.5/image-to-3d"
    image_url: str = Field(description="The image of the object to turn into a 3D model.")


class TripoH35MultiviewTo3dConfig(TripoH35ImageConfig):
    app_id: ClassVar[str] = "tripo3d/h3.5/multiview-to-3d"
    image_urls: list[str] = Field(
        min_length=2,
        max_length=4,
        description="Two to four views of the same object in front, left, back, right order.",
    )

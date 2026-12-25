"""Runway text-to-mesh and image-to-mesh generation."""

from typing import Annotated, ClassVar, Literal, Self

from pydantic import AfterValidator, ConfigDict, Field, model_validator
from pydantic_core import PydanticCustomError

from gevanni.core.errors import FieldRuleError, reject_repeats
from gevanni.core.models import Model
from gevanni.core.providers._runway_models import ImageURI, RunwayModel


def _nonblank_prompt(value: str) -> str:
    if not value.strip():
        raise PydanticCustomError("runway_mesh_prompt", "Write a nonblank mesh description.")
    return value


MeshPrompt = Annotated[str, Field(min_length=1, max_length=1024), AfterValidator(_nonblank_prompt)]


class TripoView(Model):
    model_config = ConfigDict(strict=True)
    uri: ImageURI
    type: Literal["front", "left", "back", "right"] = Field(default_factory=lambda: None)


class HunyuanView(Model):
    model_config = ConfigDict(strict=True)
    uri: ImageURI
    type: Literal[
        "front", "back", "left", "right", "top", "bottom", "left_front", "right_front"
    ] = "front"


class Seed3D30View(Model):
    model_config = ConfigDict(strict=True)
    uri: ImageURI
    type: Literal["front", "back", "left", "right", "top", "bottom"] = "front"


def _check_front_view(views: list[HunyuanView] | list[Seed3D30View]) -> None:
    sides = [view.type for view in views]
    reject_repeats("referenceImages", sides, "type")
    if "front" not in sides:
        raise FieldRuleError("Set one image's type to front in {0}.", "referenceImages")


class TripoMesh(RunwayModel):
    seed_field = "modelSeed"
    standard_face_limit: ClassVar[int] = 1500000
    faceLimit: int = Field(default_factory=lambda: None, ge=1000, le=2000000)
    texture: bool = True
    pbr: bool = True
    textureQuality: Literal["standard", "detailed"] = "standard"
    geometryQuality: Literal["standard", "detailed"] = "standard"
    modelSeed: int = Field(default_factory=lambda: None, ge=-2147483648, le=2147483647)
    textureSeed: int = Field(default_factory=lambda: None, ge=-2147483648, le=2147483647)
    autoSize: bool = False

    @model_validator(mode="after")
    def _check_face_limit(self) -> Self:
        limit = self.standard_face_limit
        if self.geometryQuality == "standard" and (self.faceLimit or 0) > limit:
            raise FieldRuleError(
                "{0} is above {limit}, the maximum when {1} is standard, its default. "
                "Lower {0} to {limit} or less, or set {1} to detailed.",
                "faceLimit",
                "geometryQuality",
                limit=limit,
            )
        return self


class TripoH35Mesh(TripoMesh):
    standard_face_limit = 2000000
    faceLimit: int = Field(default_factory=lambda: None, ge=1000, le=5000000)
    textureQuality: Literal["standard", "detailed", "extreme"] = "standard"
    upscale: bool = False


class HunyuanMesh(RunwayModel):
    generateType: Literal["Normal", "Geometry"] = "Normal"
    enablePbr: bool = False
    faceCount: int = Field(500000, ge=40000, le=1500000)

    @model_validator(mode="after")
    def _check_geometry_pbr(self) -> Self:
        if self.generateType == "Geometry" and self.enablePbr:
            raise FieldRuleError(
                "{0} Geometry cannot use {1}. Use Normal in {0} or set {1} to false.",
                "generateType",
                "enablePbr",
            )
        return self


class TripoTextToMesh(TripoMesh):
    endpoint = "text_to_mesh"
    model_name = "tripo3d_h3_1"
    promptText: MeshPrompt = Field(
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )
    imageSeed: int = Field(default_factory=lambda: None, ge=-2147483648, le=2147483647)


class TripoH35TextToMesh(TripoH35Mesh, TripoTextToMesh):
    endpoint = "text_to_mesh"
    model_name = "tripo3d_h3_5"


class HunyuanTextToMesh(HunyuanMesh):
    endpoint = "text_to_mesh"
    model_name = "hunyuan_3d_3_1_pro"
    promptText: MeshPrompt = Field(
        json_schema_extra={"ui": {"field": "textarea", "important": True}},
    )


class TripoImageToMesh(TripoMesh):
    endpoint = "image_to_mesh"
    model_name = "tripo3d_h3_1"
    referenceImages: list[TripoView] = Field(
        min_length=1, max_length=4, json_schema_extra={"ui": {"important": True}}
    )
    textureAlignment: Literal["original_image", "geometry"] = Field(default_factory=lambda: None)
    orientation: Literal["default", "align_image"] = Field(default_factory=lambda: None)

    @model_validator(mode="after")
    def _check_views(self) -> Self:
        if len(self.referenceImages) <= 1:
            return self
        sides = [image.type for image in self.referenceImages]
        expected = ("front", "left", "back", "right")[: len(sides)]
        if all(sides):
            reject_repeats("referenceImages", sides, "type")
        if set(sides) != set(expected):
            raise FieldRuleError(
                "Set {all_fields} to the distinct views {expected} for this many images.",
                *(("referenceImages", index, "type") for index in range(len(sides))),
                expected=", ".join(expected),
            )
        return self


class TripoH35ImageToMesh(TripoH35Mesh, TripoImageToMesh):
    endpoint = "image_to_mesh"
    model_name = "tripo3d_h3_5"


class HunyuanImageToMesh(HunyuanMesh):
    endpoint = "image_to_mesh"
    model_name = "hunyuan_3d_3_1_pro"
    referenceImages: list[HunyuanView] = Field(
        min_length=1, max_length=8, json_schema_extra={"ui": {"important": True}}
    )

    @model_validator(mode="after")
    def _check_views(self) -> Self:
        _check_front_view(self.referenceImages)
        return self


class Trellis2(RunwayModel):
    endpoint = "image_to_mesh"
    model_name = "trellis_2"
    seed_field = "seed"
    imageUri: ImageURI = Field(json_schema_extra={"ui": {"important": True}})
    seed: int = Field(default_factory=lambda: None)
    resolution: Literal[512, 1024, 1536] = Field(
        1024, json_schema_extra={"type": "number", "ui": {"important": True}}
    )
    textureSize: Literal[1024, 2048, 4096] = Field(2048, json_schema_extra={"type": "number"})
    decimationTarget: int = Field(500000, ge=5000, le=2000000)
    remesh: bool = True


class Seed3D30(RunwayModel):
    endpoint = "image_to_mesh"
    model_name = "seed3d_3_0"
    geometryQuality: Literal["low", "medium", "high", "xhigh", "ultra"] = "medium"
    texture: bool = True
    textureResolution: Literal["4k", "8k"] = "4k"
    referenceImages: list[Seed3D30View] = Field(
        min_length=1, max_length=6, json_schema_extra={"ui": {"important": True}}
    )

    @model_validator(mode="after")
    def _check_texture_and_views(self) -> Self:
        if not self.texture and "textureResolution" in self.model_fields_set:
            raise FieldRuleError(
                "{1} requires {0} to be true. Set {0} to true or remove {1}.",
                "texture",
                "textureResolution",
            )
        _check_front_view(self.referenceImages)
        return self


MODELS = (
    TripoTextToMesh,
    TripoH35TextToMesh,
    HunyuanTextToMesh,
    TripoImageToMesh,
    TripoH35ImageToMesh,
    HunyuanImageToMesh,
    Trellis2,
    Seed3D30,
)

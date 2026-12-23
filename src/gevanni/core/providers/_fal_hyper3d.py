"""Fal hyper3d parameter definitions migrated from falx 00425e8."""

from __future__ import annotations

from typing import Annotated, ClassVar, Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError, reject_repeats
from gevanni.core.providers._fal_models import FalModel, FalParameterFields, Omittable


class _LowpolyConfig(FalModel):
    output_modalities = ("3d",)
    face_count: int = Field(
        default=4000,
        le=10000,
        ge=200,
        description="Target number of faces in the low-poly mesh.",
    )
    geometry_file_format: Literal["fbx", "glb", "obj", "stl", "usdz"] = Field(
        default="glb",
        description="Output format. GLB, USDZ, and FBX embed textures in the file.",
    )
    rigging: bool = Field(
        default=False,
        description=(
            "Auto-rig the generated low-poly mesh and return the rigged model alongside it. Adds "
            "a second generation step, so the request takes longer."
        ),
    )
    rigging_bone_template: Literal["auto", "human", "quadruped", "bird", "dragon", "kaiju"] = Field(
        default="auto",
        description=(
            "Skeleton template for rigging. auto picks human, quadruped, bird, dragon, or kaiju "
            "from a rendered preview of the mesh. Ignored when rigging is disabled."
        ),
    )
    resolution: Literal["Basic", "High"] = Field(
        default="Basic",
        description="Texture resolution. Basic gives 2K textures and High gives 4K textures.",
    )
    mesh_mode: Literal["Quad", "Raw", "NGon"] = Field(
        default="Quad",
        description=(
            "Polygon type. Quad uses quadrilaterals, Raw uses triangles, and NGon uses polygons."
        ),
    )
    rigging_skinning_method: Literal["shell", "core"] = Field(
        default="shell",
        description=(
            "Skin weighting for rigging. shell favors smooth weights on the visible mesh for "
            "general use; core concentrates influences around the structure for precise humanoid "
            "joints. Ignored when rigging is disabled."
        ),
    )


class _LowpolyGenerationConfig(_LowpolyConfig):
    texture_mode: Literal["extreme-low", "low", "medium", "high", "extreme-high", "legacy"] = Field(
        default="medium",
        description=(
            "Texture detail. Higher levels add detail but take longer. extreme-high gives 6K "
            "textures, or 12K with High resolution. legacy uses the older texture pipeline."
        ),
    )
    uhd_texture: bool = Field(
        default=False,
        description=(
            "Double the texture resolution to sharpen fine detail. Has no effect with "
            "extreme-high. Turn it off if artifacts appear."
        ),
    )
    material: Literal["PBR", "Shaded", "Hybrid", "All", "None"] = Field(
        default="Shaded",
        description="Texture material. None returns geometry without textures.",
    )


class Hyper3dLowpolyImageTo3dConfig(_LowpolyGenerationConfig):
    app_id: ClassVar[str] = "hyper3d/lowpoly/image-to-3d"
    image_urls: list[str] = Field(
        ...,
        max_length=5,
        min_length=1,
        description="One to five images of the object, used for both the mesh and the textures.",
        json_schema_extra={"ui": {"important": True}},
    )
    prompt: str = Field(
        default="",
        max_length=1024,
        description=(
            "Optional description of details the images do not show clearly, such as surface "
            "materials."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_labels: Omittable[
        list[Literal["F", "FL", "FR", "B", "BL", "BR", "L", "R", "U", "D", "?"]]
    ] = Field(
        max_length=5,
        description=(
            "Optional viewing direction of each image, in image_urls order: F front, FL "
            "front-left, FR front-right, B back, BL back-left, BR back-right, L left, R right, U "
            "top, D bottom, ? unknown. Leave empty to label every image unknown."
        ),
    )

    @model_validator(mode="after")
    def validate_one_label_per_image(self) -> Self:
        # fal's backend refused a label count that differs with a 422 (2026-12-10).
        if self.image_labels is not None and len(self.image_labels) != len(self.image_urls):
            raise FieldRuleError(
                "{0} has {labels} labels, but {1} has {images} images, and each image needs one "
                "label. Give one label per image in {0}, or leave {0} empty.",
                "image_labels",
                "image_urls",
                labels=len(self.image_labels),
                images=len(self.image_urls),
            )
        return self


class Hyper3dLowpolyMeshTo3dConfig(_LowpolyConfig):
    app_id: ClassVar[str] = "hyper3d/lowpoly/mesh-to-3d"
    model_url: str = Field(
        ...,
        min_length=1,
        description="URL of the mesh to simplify: OBJ, GLB, STL, FBX, USD, USDA, USDZ, or USDC.",
        json_schema_extra={"ui": {"important": True}},
    )
    transfer_texture: bool = Field(
        default=True,
        description=(
            "Transfer the original textures to the simplified mesh. Disable to return geometry "
            "only."
        ),
    )


class Hyper3dLowpolyTextTo3dConfig(_LowpolyGenerationConfig):
    app_id: ClassVar[str] = "hyper3d/lowpoly/text-to-3d"
    prompt: str = Field(
        ...,
        max_length=1024,
        pattern="\\S",
        description="Text description of the object to generate.",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )


class Hyper3dRigHierarchyNode(FalParameterFields):
    name: str = Field(
        ...,
        min_length=1,
        pattern="\\S",
        description="Bone name.",
    )
    length: float | None = Field(
        default=None,
        gt=0,
        description=(
            "Bone length along local +Y in input model units. Omit for automatic calculation; "
            "explicit null is not accepted."
        ),
    )
    parent: int = Field(
        ...,
        ge=-1,
        description="Parent node index, or -1 for the root.",
    )
    transform: list[float] | None = Field(
        default=None,
        description="Optional flat bone transform in input model coordinates.",
    )

    @model_validator(mode="after")
    def reject_explicit_null_length(self) -> Self:
        if "length" in self.model_fields_set and self.length is None:
            raise FieldRuleError(
                "{0} is null, but it must be a number when it is given. Leave {0} out of "
                "the bone for automatic calculation, or write a length greater than 0.",
                "length",
            )
        return self


class Hyper3dRiggingConfig(FalModel):
    output_modalities = ("3d",)
    app_id: ClassVar[str] = "hyper3d/rigging"
    model_url: str = Field(
        ...,
        min_length=1,
        description=(
            "URL of a self-contained mesh with embedded resources: OBJ, GLB, STL, FBX, USD, "
            "USDA, USDZ, or USDC. Geometry, embedded materials, and textures are preserved "
            "without remeshing or texture generation. **Important**: Before uploading, ensure "
            "the model uses a right-handed coordinate system with +Y up and +Z forward (the "
            "direction the character faces); +X points to the character's own left. Rigging "
            "centers and uniformly scales the model, but does not automatically rotate it to "
            "face forward. Correct the orientation before exporting and uploading."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    skeleton_description: str | None = Field(
        default=None,
        pattern="\\S",
        description=(
            "Nonblank text describing anatomy and limbs. Requires bone_template=custom and "
            "replaces hierarchy. Uses image_url when provided, otherwise text only."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    bone_template: Literal["auto", "human", "quadruped", "bird", "dragon", "kaiju", "custom"] = (
        Field(
            default="auto",
            description=(
                "Skeleton template. auto selects human, quadruped, bird, dragon, or kaiju using "
                "image_url or a rendered model preview when no image is supplied. Presets forbid "
                "hierarchy and skeleton_description; custom requires exactly one."
            ),
            json_schema_extra={"ui": {"important": True}},
        )
    )
    geometry_file_format: Literal["glb", "fbx", "usdz"] = Field(
        default="fbx",
        description="Choose one output format for the rigged mesh: GLB, FBX, or USDZ.",
    )
    animation_presets: Omittable[list[str]] = Field(
        max_length=10,
        description=(
            "Up to 10 distinct stock animation IDs compatible with the skeleton. Use "
            "/rigging/animations to look up IDs, names, descriptions, and loop information. "
            "Mutually exclusive with animation_urls; leave both empty for an unanimated export."
        ),
    )
    hierarchy: list[Hyper3dRigHierarchyNode] | None = Field(
        default=None,
        min_length=1,
        max_length=256,
        description=(
            "1–256 bones defining a custom skeleton as a flat list. Requires "
            "bone_template=custom; cannot accompany skeleton_description."
        ),
    )
    image_url: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "Optional JPG, PNG, or WebP reference guiding automatic template selection and "
            "skeleton_description. If omitted, auto renders a model preview and "
            "skeleton_description is processed as text only. Does not trigger texture "
            "generation."
        ),
    )
    animation_urls: Omittable[list[Annotated[str, Field(min_length=1)]]] = Field(
        max_length=10,
        description=(
            "Up to 10 FBX URLs matching this rig, each nonempty, at most 25 MiB, and containing "
            "exactly one Take. Mutually exclusive with animation_presets; leave both empty for "
            "an unanimated export."
        ),
    )
    skinning_method: Literal["shell", "core"] = Field(
        default="shell",
        description=(
            "shell favors smooth weights on the visible mesh for general use; core concentrates "
            "influences around the structure for precise humanoid joints."
        ),
    )
    in_place: bool = Field(
        default=False,
        description=(
            "Export looping stock animations in place. Non-looping clips are unchanged. Cannot "
            "be enabled with animation_urls."
        ),
    )

    @model_validator(mode="after")
    def validate_skeleton_and_animations(self) -> Self:
        has_hierarchy = self.hierarchy is not None
        has_description = self.skeleton_description is not None
        if self.bone_template == "custom":
            if has_hierarchy == has_description:
                raise FieldRuleError(
                    '{0} "custom" needs exactly one of {1} and {2}. '
                    "Write a value in one of them and leave the other empty.",
                    "bone_template",
                    "hierarchy",
                    "skeleton_description",
                )
        elif has_hierarchy or has_description:
            raise FieldRuleError(
                '{0} requires {1} to be "custom". Set {1} to "custom", or leave {0} empty.',
                "hierarchy" if has_hierarchy else "skeleton_description",
                "bone_template",
            )
        for index, bone in enumerate(self.hierarchy or []):
            if bone.parent >= len(self.hierarchy):
                raise FieldRuleError(
                    "{0} is {parent}, but hierarchy holds {count} {bones}, counted from 0. "
                    "Use -1 for the root or an index below {count} in {0}.",
                    ("hierarchy", index, "parent"),
                    parent=bone.parent,
                    count=len(self.hierarchy),
                    bones="bone" if len(self.hierarchy) == 1 else "bones",
                )
        if self.animation_presets and self.animation_urls:
            raise FieldRuleError.conflict("animation_presets", "animation_urls")
        reject_repeats("animation_presets", self.animation_presets or [])
        if self.in_place and self.animation_urls:
            raise FieldRuleError(
                "{0} cannot be true when {1} has values. Set {0} to false, or leave {1} empty.",
                "in_place",
                "animation_urls",
            )
        return self


class Hyper3dRiggingAnimationsConfig(FalModel):
    output_modalities = ("data",)
    app_id: ClassVar[str] = "hyper3d/rigging/animations"
    # SP-GEVANNI-161: category is the author-selected primary control for this lookup.
    category: (
        Literal[
            "human",
            "canine",
            "bird",
            "fish",
            "heavyhooved",
            "leanhooved",
            "lizard",
            "rodentia",
            "seaturtle",
        ]
        | None
    ) = Field(
        default=None,
        description="Filter stock animations by category. Omit to list all categories.",
        json_schema_extra={"ui": {"important": True}},
    )

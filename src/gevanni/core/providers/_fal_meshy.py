"""Fal meshy parameter definitions migrated from falx 00425e8."""

from __future__ import annotations

from typing import Annotated, ClassVar, Literal, Self

from pydantic import Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._fal_models import FalModel


def validate_animation_action(model: FalModel) -> None:
    if model.enable_animation and not 0 <= model.animation_action_id <= 696:
        raise FieldRuleError(
            "{0} must be between 0 and 696 when {1} is true, but it is {action}. "
            "Choose an {0} from 0 to 696, or set {1} to false.",
            "animation_action_id",
            "enable_animation",
            action=model.animation_action_id,
        )


def validate_rigged_animation(model: FalModel) -> None:
    """An animation preset needs the rig, and an ID from Meshy's library."""
    if model.enable_animation and not model.enable_rigging:
        raise FieldRuleError(
            "{0} requires {1} to be true. Set {1} to true, or set {0} to false.",
            "enable_animation",
            "enable_rigging",
        )
    validate_animation_action(model)


def validate_n1_text_texture(model: FalModel) -> None:
    """Text-to-3D full mode textures from one source; meshy-n1 needs the reference image."""
    if model.mode != "full":
        return
    if model.texture_model == "meshy-n1":
        reject_n1_texture_options(model)
        if model.texture_image_url is None:
            raise FieldRuleError(
                '{0} "meshy-n1" requires {1}. Write a value in {1}, or choose another {0}.',
                "texture_model",
                "texture_image_url",
            )
    if model.texture_prompt is not None and model.texture_image_url is not None:
        raise FieldRuleError.conflict("texture_prompt", "texture_image_url")


def reject_n1_quad_remesh(model: FalModel) -> None:
    """Meshy 7's meshy-n1 texture model cannot texture a remeshed quad mesh."""
    if model.topology == "quad" and model.should_remesh:
        raise FieldRuleError(
            '{0} "meshy-n1" cannot use {1} "quad" with {2}. '
            'Set {1} to "triangle", set {2} to false, or choose another {0}.',
            "texture_model",
            "topology",
            "should_remesh",
        )


def reject_n1_texture_options(model: FalModel) -> None:
    """The meshy-n1 texture model takes neither a texture prompt nor PBR maps."""
    if model.texture_prompt is not None:
        raise FieldRuleError(
            '{0} "meshy-n1" cannot use {1}. Leave {1} empty, or choose another {0}.',
            "texture_model",
            "texture_prompt",
        )
    if model.enable_pbr:
        raise FieldRuleError(
            '{0} "meshy-n1" cannot use {1}. Set {1} to false, or choose another {0}.',
            "texture_model",
            "enable_pbr",
        )


class MeshyReliefConfig(FalModel):
    app_id: ClassVar[str] = "meshy/relief"
    image_url: str = Field(
        default=...,
        description=(
            "Photo to turn into a relief. Works best with one clear subject on a plain "
            "background. JPG, PNG or WebP up to 20 MB."
        ),
    )
    variant: Literal["low", "high"] = Field(
        default="low",
        description=(
            "Relief depth. 'low' gives slight depth and finer detail (patterns, badges, "
            "seals); 'high' gives bold, sculptural depth (pets, portraits, characters)."
        ),
    )
    should_generate_model: bool = Field(
        default=True,
        description=(
            "Generate the STL and GLB relief models. Set to false to return only the "
            "16-bit depth map."
        ),
    )
    size_mm: float = Field(
        default=60,
        ge=20,
        le=250,
        description=(
            "Length of the photo's long side in millimeters, measured flat before any bend."
        ),
    )
    carving_mode: Literal["emboss", "engrave"] = Field(
        default="emboss",
        description=(
            "'emboss' makes the nearer parts stand out; 'engrave' inverts the depth so "
            "they are cut in."
        ),
    )
    carving_depth_mm: float | None = Field(
        default=None,
        ge=0,
        le=60,
        description="Carving depth in millimeters. Defaults to 3 for 'low' and 6 for 'high'.",
    )
    remove_base: bool = Field(
        default=False,
        description=(
            "Cut away the background and build no base plate. A high removal_threshold, or "
            "a carving depth of 0, can produce an empty model."
        ),
    )
    removal_threshold: float | None = Field(
        default=None,
        ge=0.01,
        le=1,
        description=(
            "Only used with remove_base. Depth below which the background is cut, on the "
            "depth map's 0-1 scale. Defaults to 0.01."
        ),
    )
    base_thickness_mm: float | None = Field(
        default=None,
        ge=0.1,
        le=10,
        description=(
            "Base plate thickness in millimeters. Defaults to 1. Not allowed with remove_base."
        ),
    )
    bend_mode: Literal["off", "convex", "concave"] = Field(
        default="off",
        description="Bend the relief into a convex or concave curve.",
    )
    bend_axis: Literal["xz", "yz"] = Field(
        default="xz",
        description="Bend axis: 'xz' curls the left and right edges, 'yz' the top and bottom.",
    )
    bend_angle: float = Field(
        default=60,
        ge=0,
        le=360,
        description="Bend angle in degrees. Under 1 stays flat.",
    )
    mesh_resolution: int = Field(
        default=1024,
        ge=512,
        le=2048,
        description=(
            "Mesh points along the long side. At 2048, files reach about 150 MB (GLB) and "
            "300 MB (STL), and a bend can push the STL to about 800 MB."
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="If set to true, input data will be checked for safety before processing.",
    )

    @model_validator(mode="after")
    def validate_base_thickness(self) -> Self:
        if self.remove_base and self.base_thickness_mm is not None:
            raise FieldRuleError(
                "{0} cannot be set when {1} is true. Leave {0} empty, or set {1} to false.",
                "base_thickness_mm",
                "remove_base",
            )
        return self


class MeshyV7RetextureConfig(FalModel):
    app_id: ClassVar[str] = "meshy/v7/retexture"
    model_url: str = Field(
        ...,
        description=(
            "URL or base64 data URI of a 3D model to texture. Supports .glb, .gltf, .obj, .fbx, "
            ".stl formats. Can be a publicly accessible URL or data URI with MIME type "
            "application/octet-stream."
        ),
    )
    text_style_prompt: str | None = Field(
        default=None,
        max_length=800,
        description=(
            "Describe your desired texture style using text. Maximum 800 characters. Required "
            "if image_style_url is not provided."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_style_url: str | None = Field(
        default=None,
        description=(
            "2D image to guide the texturing process. Supports .jpg, .jpeg, .png, and .webp "
            "formats. Required if text_style_prompt is not provided. If both are provided, "
            "image_style_url takes precedence."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    texture_resolution: Literal["2k", "4k", "8k"] = Field(
        default="2k",
        description=(
            "Base color resolution: 2k (2048), 4k (4096), or 8k (8192). 4k and 8k require Meshy "
            "6 or 7. At 8k, PBR maps are 4k and no emission map is generated."
        ),
    )
    enable_original_uv: bool = Field(
        default=True,
        description=(
            "Use the original UV mapping of the model instead of generating new UVs. If the "
            "model has no original UV, output quality may be reduced."
        ),
    )
    enable_pbr: bool = Field(
        default=False,
        description="Generate PBR Maps (metallic, roughness, normal) in addition to base color.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="If set to true, input data will be checked for safety before processing.",
    )

    @model_validator(mode="after")
    def validate_style_source(self) -> Self:
        if self.text_style_prompt is None and self.image_style_url is None:
            raise FieldRuleError.one_of("text_style_prompt", "image_style_url")
        return self


class MeshyV6RetextureConfig(MeshyV7RetextureConfig):
    app_id: ClassVar[str] = "meshy/v6/retexture"


class MeshyV6LiteRetextureConfig(MeshyV7RetextureConfig):
    app_id: ClassVar[str] = "meshy/v6-lite/retexture"
    # fal's backend refused 4k with a 422: "4k and 8k textures require meshy-6, meshy-7, or
    # latest" (called directly on 2026-12-10).
    texture_resolution: Literal["2k"] = Field(
        default="2k",
        description="Texture resolution. Meshy 6 Lite makes 2k textures only.",
    )


class MeshyN1RetextureConfig(FalModel):
    app_id: ClassVar[str] = "meshy/n1/retexture"
    model_url: str = Field(
        default=...,
        description=(
            "URL or base64 data URI of a 3D model to texture. Supports .glb, .gltf, .obj, "
            ".fbx, .stl formats. Can be a publicly accessible URL or data URI with MIME "
            "type application/octet-stream."
        ),
    )
    image_style_url: str | None = Field(
        default=None,
        description=(
            "Single reference image, treated as the front view. Required if "
            "multiview_image_urls is not provided. Supports .jpg, .jpeg, .png, and .webp "
            "formats."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    multiview_image_urls: list[str] | None = Field(
        default=None,
        min_length=1,
        max_length=4,
        description=(
            "1 to 4 reference views of the target texture (first is the front view, order "
            "of the rest is irrelevant). Cannot be combined with image_style_url."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    enable_original_uv: bool = Field(
        default=True,
        description=(
            "Use the original UV mapping of the model instead of generating new UVs. If "
            "the model has no original UV, output quality may be reduced."
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="If set to true, input data will be checked for safety before processing.",
    )

    @model_validator(mode="after")
    def validate_reference_source(self) -> Self:
        if (self.image_style_url is None) == (self.multiview_image_urls is None):
            raise FieldRuleError.exactly_one_of("image_style_url", "multiview_image_urls")
        return self


class _MeshyRiggingConfig(FalModel):
    height_meters: float = Field(
        default=1.7,
        gt=0,
        description="Approximate height of the character in meters.",
    )
    skeleton_template: (
        Literal[
            "mixamo",
            "ue5_mannequin",
            "unity_humanoid",
            "maya_human_ik",
            "blender_rigify_basic_human",
            "max_biped",
            "cc5_hd_neutral_base",
            "daz_genesis9",
            "meshyrig",
        ]
        | None
    ) = Field(
        default=None,
        description=(
            "Skeleton template for the rig. Animations made from the rig use the same "
            "skeleton. Leave unset for Meshy's default skeleton (meshyrig). Some models "
            "can only be rigged on meshyrig without fingers; those requests fail with a "
            "422."
        ),
    )
    include_fingers: bool = Field(
        default=False,
        description="Rig the character's fingers. Works with any skeleton template.",
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="If set to true, input data will be checked for safety before processing.",
    )


class MeshyRiggingConfig(_MeshyRiggingConfig):
    app_id: ClassVar[str] = "meshy/rigging"
    model_url: str = Field(
        default=...,
        min_length=1,
        description=(
            "URL of a 3D model in GLB format to rig. Can be any publicly accessible URL — "
            "works with models generated by Hunyuan, Trellis, Meshy, or any other 3D "
            "generation tool. The model must be a humanoid character with clearly defined "
            "limbs."
        ),
    )
    enable_animation: bool = Field(
        default=False,
        description="Apply an animation preset to the rigged model.",
    )
    animation_action_id: int = Field(
        default=92,
        description=(
            "Animation preset ID from Meshy's library. Only used when enable_animation is "
            'true; in that case it must be in [0, 696] (``0`` is the "Idle" preset) and is '
            "otherwise rejected with a 422. See "
            "https://docs.meshy.ai/en/api/animation-library for available action IDs."
        ),
    )

    @model_validator(mode="after")
    def validate_animation_action(self) -> Self:
        validate_animation_action(self)
        return self


class MeshyRiggingMultiAnimationConfig(_MeshyRiggingConfig):
    app_id: ClassVar[str] = "meshy/rigging/multi-animation"
    model_url: str = Field(
        default=...,
        min_length=1,
        description=(
            "URL of a 3D model in GLB format to rig and animate. Can be any publicly "
            "accessible URL — works with models generated by Hunyuan, Trellis, Meshy, or "
            "any other 3D generation tool. The model must be a humanoid character with "
            "clearly defined limbs."
        ),
    )
    animation_action_ids: list[Annotated[int, Field(ge=0, le=696)]] = Field(
        default=...,
        min_length=1,
        description=(
            "Animation preset IDs from Meshy's library. One animation clip is generated "
            "per ID against the same rig and returned in the 'animations' output array, in "
            "request order. Must contain at least one ID. Each ID must be in [0, 696], at "
            "most 10 distinct clips may be requested, and duplicate IDs are de-duplicated. "
            "See https://docs.meshy.ai/en/api/animation-library for available IDs."
        ),
    )

    @model_validator(mode="after")
    def validate_distinct_clip_count(self) -> Self:
        count = len(set(self.animation_action_ids))
        if count > 10:
            raise FieldRuleError(
                "{0} requests {count} distinct clips, but at most 10 are allowed. "
                "Remove IDs from {0} until at most 10 distinct IDs remain.",
                "animation_action_ids",
                count=count,
            )
        return self


class _MeshySmartTopologyConfig(FalModel):
    target_polycount: int = Field(
        default=15000,
        ge=100,
        le=30000,
        description=(
            "Target number of triangles in the generated model. Smart Topology output is "
            "triangle-only."
        ),
    )
    pose_mode: Literal["a-pose", "t-pose", ""] = Field(
        default="",
        description=(
            "Pose mode for the generated model. 'a-pose' generates an A-pose, 't-pose' "
            "generates a T-pose, empty string for no specific pose."
        ),
    )
    enable_rigging: bool = Field(
        default=False,
        description=(
            "Automatically rig the generated model as a humanoid character. Includes basic "
            "walking and running animations. Best results with humanoid characters that "
            "have clearly defined limbs."
        ),
    )
    rigging_height_meters: float = Field(
        default=1.7,
        gt=0,
        description=(
            "Approximate height of the character in meters. Only used when enable_rigging is true."
        ),
    )
    skeleton_template: (
        Literal[
            "mixamo",
            "ue5_mannequin",
            "unity_humanoid",
            "maya_human_ik",
            "blender_rigify_basic_human",
            "max_biped",
            "cc5_hd_neutral_base",
            "daz_genesis9",
            "meshyrig",
        ]
        | None
    ) = Field(
        default=None,
        description=(
            "Skeleton template for the rig. Animations made from the rig use the same "
            "skeleton. Leave unset for Meshy's default skeleton (meshyrig). Some models "
            "can only be rigged on meshyrig without fingers; those requests fail with a "
            "422. Only used when enable_rigging is true."
        ),
    )
    include_fingers: bool = Field(
        default=False,
        description=(
            "Rig the character's fingers. Works with any skeleton template. Only used when "
            "enable_rigging is true."
        ),
    )
    enable_animation: bool = Field(
        default=False,
        description=(
            "Apply an animation preset to the rigged model. Requires enable_rigging to be true."
        ),
    )
    animation_action_id: int = Field(
        default=92,
        description=(
            "Animation preset ID from Meshy's library. Only used when enable_animation is "
            "true; in that case it must be in [0, 696]. See "
            "https://docs.meshy.ai/en/api/animation-library for available action IDs."
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="If set to true, input data will be checked for safety before processing.",
    )

    @model_validator(mode="after")
    def validate_animation(self) -> Self:
        validate_rigged_animation(self)
        return self


class MeshyT25ImageTo3dConfig(_MeshySmartTopologyConfig):
    app_id: ClassVar[str] = "meshy/t2.5/image-to-3d"
    image_url: str = Field(
        default=...,
        description=(
            "Image URL or base64 data URI for 3D model creation. Supports .jpg, .jpeg, and "
            ".png formats. Also supports AVIF and HEIF formats which will be automatically "
            "converted."
        ),
    )
    should_texture: bool = Field(
        default=True,
        description="Whether to generate textures",
    )
    texture_model: Literal["default", "meshy-7", "meshy-n1", "meshy-6-lite"] = Field(
        default="default",
        description=(
            "Model that textures the generated mesh, in the same task. 'default' uses "
            "Meshy's default texture model for T2/T2.5 (Meshy 7). Ignored when "
            "should_texture is false. meshy-n1 makes a 2K base color texture from "
            "reference images only: it rejects texture_prompt and enable_pbr. With "
            "meshy-n1, texture_image_url is used as the front view, or the input image "
            "when it is unset."
        ),
    )
    enable_pbr: bool = Field(
        default=False,
        description="Generate PBR Maps (metallic, roughness, normal) in addition to base color",
    )
    texture_prompt: str | None = Field(
        default=None,
        max_length=800,
        description="Text prompt to guide the texturing process. Maximum 800 characters.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    texture_image_url: str | None = Field(
        default=None,
        description="2D image to guide the texturing process",
    )

    @model_validator(mode="after")
    def validate_texture_model(self) -> Self:
        if self.should_texture and self.texture_model == "meshy-n1":
            reject_n1_texture_options(self)
        return self


class MeshyT2ImageTo3dConfig(MeshyT25ImageTo3dConfig):
    app_id: ClassVar[str] = "meshy/t2/image-to-3d"
    target_polycount: int = Field(
        default=4000,
        ge=100,
        le=15000,
        description=(
            "Target number of triangles in the generated model. Smart Topology output is "
            "triangle-only."
        ),
    )


class MeshyT25TextTo3dConfig(_MeshySmartTopologyConfig):
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "meshy/t2.5/text-to-3d"
    prompt: str = Field(
        default=...,
        max_length=600,
        description="Describe what kind of object the 3D model is. Maximum 600 characters.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    mode: Literal["preview", "full"] = Field(
        default="full",
        description=(
            "Generation mode. 'preview' returns untextured Smart Topology geometry only, "
            "'full' also textures it (preview + refine)."
        ),
    )
    seed: int | None = Field(
        default=None,
        description=(
            "Seed for reproducible results. Same prompt and seed usually generate the same result."
        ),
    )
    enable_pbr: bool = Field(
        default=False,
        description="Generate PBR Maps (metallic, roughness, normal) in addition to base color.",
    )
    enable_prompt_expansion: bool = Field(
        default=False,
        description=(
            "Whether to enable prompt expansion. This will use a large language model to "
            "expand the prompt with additional details while maintaining the original "
            "meaning."
        ),
    )
    texture_prompt: str | None = Field(
        default=None,
        max_length=800,
        description=(
            "Additional text prompt to guide the texturing process (only used in 'full' "
            "mode). Maximum 800 characters. Cannot be combined with texture_image_url."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    texture_image_url: str | None = Field(
        default=None,
        description=(
            "2D image to guide the texturing process (only used in 'full' mode). Cannot be "
            "combined with texture_prompt."
        ),
    )
    texture_model: Literal["meshy-7.1", "meshy-n1"] = Field(
        default="meshy-7.1",
        description=(
            "Model for the texturing (refine) step, only used in 'full' mode. meshy-n1 "
            "makes a 2K base color texture from texture_image_url, which it requires; it "
            "rejects texture_prompt and enable_pbr."
        ),
    )

    @model_validator(mode="after")
    def validate_texture_sources(self) -> Self:
        validate_n1_text_texture(self)
        return self


class MeshyT2TextTo3dConfig(MeshyT25TextTo3dConfig):
    app_id: ClassVar[str] = "meshy/t2/text-to-3d"
    target_polycount: int = Field(
        default=4000,
        ge=100,
        le=15000,
        description=(
            "Target number of triangles in the generated model. Smart Topology output is "
            "triangle-only."
        ),
    )


class MeshyV7ImageTo3dConfig(FalModel):
    app_id: ClassVar[str] = "meshy/v7/image-to-3d"
    image_url: str = Field(
        ...,
        description=(
            "Image URL or base64 data URI for 3D model creation. Supports .jpg, .jpeg, and .png "
            "formats. Also supports AVIF and HEIF formats which will be automatically "
            "converted."
        ),
    )
    model_type: Literal["standard"] = Field(
        default="standard",
        description=(
            "Type of 3D mesh generation. Only 'standard' is supported; Smart Topology has its "
            "own endpoints (/t2.5 and /t2)."
        ),
    )
    topology: Literal["quad", "triangle"] = Field(
        default="triangle",
        description=(
            "Specify the topology of the generated model. Quad for smooth surfaces, Triangle "
            "for detailed geometry."
        ),
    )
    target_polycount: int = Field(
        default=30_000,
        ge=100,
        le=300_000,
        description="Target number of polygons in the generated model.",
    )
    symmetry_mode: Literal["off", "auto", "on"] = Field(
        default="auto",
        description=(
            "Controls symmetry behavior during model generation. Off disables symmetry, Auto "
            "determines it automatically, On enforces symmetry."
        ),
    )
    should_remesh: bool = Field(
        default=True,
        description="Whether to enable the remesh phase",
    )
    should_texture: bool = Field(
        default=True,
        description="Whether to generate textures",
    )
    texture_model: Literal["meshy-7", "meshy-n1", "meshy-6-lite"] | None = Field(
        default=None,
        description=(
            "Model that textures the generated mesh, in the same task. Leave unset to use the "
            "endpoint model's default texture model. Ignored when should_texture is false. "
            "meshy-n1 makes a 2K base color texture from reference images only: it rejects "
            "texture_prompt, enable_pbr, and quad topology with remeshing. With meshy-n1, "
            "texture_image_url is used as the front view, or the input image when it is unset."
        ),
    )
    enable_pbr: bool = Field(
        default=False,
        description="Generate PBR Maps (metallic, roughness, normal) in addition to base color",
    )
    is_a_t_pose: bool = Field(
        default=False,
        deprecated=True,
        description="Deprecated: use pose_mode instead. When true, generates a T-pose model.",
    )
    pose_mode: Literal["a-pose", "t-pose", ""] = Field(
        default="",
        description=(
            "Pose mode for the generated model. 'a-pose' generates an A-pose, 't-pose' "
            "generates a T-pose, empty string for no specific pose."
        ),
    )
    texture_prompt: str | None = Field(
        default=None,
        max_length=800,
        description="Text prompt to guide the texturing process. Maximum 800 characters.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    texture_image_url: str | None = Field(
        default=None,
        description="2D image to guide the texturing process",
    )
    enable_rigging: bool = Field(
        default=False,
        description=(
            "Automatically rig the generated model as a humanoid character. Includes basic "
            "walking and running animations. Best results with humanoid characters that have "
            "clearly defined limbs."
        ),
    )
    rigging_height_meters: float = Field(
        default=1.7,
        gt=0,
        description=(
            "Approximate height of the character in meters. Only used when enable_rigging is true."
        ),
    )
    skeleton_template: (
        Literal[
            "mixamo",
            "ue5_mannequin",
            "unity_humanoid",
            "maya_human_ik",
            "blender_rigify_basic_human",
            "max_biped",
            "cc5_hd_neutral_base",
            "daz_genesis9",
            "meshyrig",
        ]
        | None
    ) = Field(
        default=None,
        description=(
            "Skeleton template for the rig. Animations made from the rig use the same skeleton. "
            "Leave unset for Meshy's default skeleton (meshyrig). Some models can only be "
            "rigged on meshyrig without fingers; those requests fail with a 422. Only used when "
            "enable_rigging is true."
        ),
    )
    include_fingers: bool = Field(
        default=False,
        description=(
            "Rig the character's fingers. Works with any skeleton template. Only used when "
            "enable_rigging is true."
        ),
    )
    enable_animation: bool = Field(
        default=False,
        description=(
            "Apply an animation preset to the rigged model. Requires enable_rigging to be true."
        ),
    )
    animation_action_id: int = Field(
        default=92,
        description=(
            "Animation preset ID from Meshy's library. Only used when enable_animation is true; "
            'in that case it must be in [0, 696] (``0`` is the "Idle" preset) and is otherwise '
            "rejected with a 422. See https://docs.meshy.ai/en/api/animation-library for "
            "available action IDs."
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description="If set to true, input data will be checked for safety before processing.",
    )
    geometry_resolution: Literal["standard", "2k"] | None = Field(
        default=None,
        description="Geometry resolution. Meshy-7 supports standard and 2k.",
    )
    ultra_mode: bool = Field(
        default=False,
        deprecated=True,
        description=(
            "Deprecated: use geometry_resolution='2k'. If both fields are provided, "
            "geometry_resolution takes precedence."
        ),
    )

    @model_validator(mode="after")
    def validate_rigging_and_texture(self) -> Self:
        validate_rigged_animation(self)
        if self.should_texture and self.texture_model == "meshy-n1":
            reject_n1_texture_options(self)
            reject_n1_quad_remesh(self)
        return self


class MeshyV7TextTo3dConfig(FalModel):
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "meshy/v7/text-to-3d"
    prompt: str = Field(
        ...,
        max_length=600,
        description="Describe what kind of object the 3D model is. Maximum 600 characters.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    mode: Literal["preview", "full"] = Field(
        default="full",
        description=(
            "Generation mode. 'preview' returns untextured geometry only, 'full' "
            "returns textured model (preview + refine)."
        ),
    )
    seed: int | None = Field(
        default=None,
        description=(
            "Seed for reproducible results. Same prompt and seed usually generate the same result."
        ),
    )
    model_type: Literal["standard"] = Field(
        default="standard",
        description=(
            "Type of 3D mesh generation. Only 'standard' is supported; Smart Topology has its "
            "own endpoints (/t2.5 and /t2)."
        ),
    )
    topology: Literal["quad", "triangle"] = Field(
        default="triangle",
        description=(
            "Specify the topology of the generated model. Quad for smooth surfaces, "
            "Triangle for detailed geometry."
        ),
    )
    target_polycount: int = Field(
        default=30_000,
        ge=100,
        le=300_000,
        description="Target number of polygons in the generated model.",
    )
    should_remesh: bool = Field(
        default=True,
        description=(
            "Whether to enable the remesh phase. When false, returns unprocessed triangular mesh."
        ),
    )
    symmetry_mode: Literal["off", "auto", "on"] = Field(
        default="auto",
        description="Controls symmetry behavior during model generation.",
    )
    enable_pbr: bool = Field(
        default=False,
        description=("Generate PBR Maps (metallic, roughness, normal) in addition to base color."),
    )
    is_a_t_pose: bool = Field(
        default=False,
        deprecated=True,
        description=("Deprecated: use pose_mode instead. When true, generates a T-pose model."),
    )
    pose_mode: Literal["a-pose", "t-pose", ""] = Field(
        default="",
        description=(
            "Pose mode for the generated model. 'a-pose' generates an A-pose, "
            "'t-pose' generates a T-pose, empty string for no specific pose."
        ),
    )
    enable_prompt_expansion: bool = Field(
        default=False,
        description=(
            "Whether to enable prompt expansion. This will use a large language model "
            "to expand the prompt with additional details while maintaining the "
            "original meaning."
        ),
    )
    texture_prompt: str | None = Field(
        default=None,
        max_length=800,
        description=(
            "Additional text prompt to guide the texturing process (only used in "
            "'full' mode). Maximum 800 characters. Cannot be combined with texture_image_url."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    texture_image_url: str | None = Field(
        default=None,
        description=(
            "2D image to guide the texturing process (only used in 'full' mode). "
            "Cannot be combined with texture_prompt."
        ),
    )
    texture_model: Literal["meshy-n1"] | None = Field(
        default=None,
        description=(
            "Model for the texturing (refine) step, only used in 'full' mode. Leave unset to "
            "texture with the endpoint's model. meshy-n1 makes a 2K base color texture from a "
            "reference image only: it rejects texture_prompt, enable_pbr, and quad topology "
            "with remeshing, and needs texture_image_url unless the endpoint is v7.1 "
            "(whose preview stores a reference image)."
        ),
    )
    enable_rigging: bool = Field(
        default=False,
        description=(
            "Automatically rig the generated model as a humanoid character. Includes "
            "basic walking and running animations. Best results with humanoid "
            "characters that have clearly defined limbs."
        ),
    )
    rigging_height_meters: float = Field(
        default=1.7,
        gt=0,
        description=(
            "Approximate height of the character in meters. Only used when enable_rigging is true."
        ),
    )
    skeleton_template: (
        Literal[
            "mixamo",
            "ue5_mannequin",
            "unity_humanoid",
            "maya_human_ik",
            "blender_rigify_basic_human",
            "max_biped",
            "cc5_hd_neutral_base",
            "daz_genesis9",
            "meshyrig",
        ]
        | None
    ) = Field(
        default=None,
        description=(
            "Skeleton template for the rig. Animations made from the rig use the same skeleton. "
            "Leave unset for Meshy's default skeleton (meshyrig). Some models can only be "
            "rigged on meshyrig without fingers; those requests fail with a 422. Only used when "
            "enable_rigging is true."
        ),
    )
    include_fingers: bool = Field(
        default=False,
        description=(
            "Rig the character's fingers. Works with any skeleton template. Only used when "
            "enable_rigging is true."
        ),
    )
    enable_animation: bool = Field(
        default=False,
        description=(
            "Apply an animation preset to the rigged model. Requires enable_rigging to be true."
        ),
    )
    animation_action_id: int = Field(
        default=92,
        description=(
            "Animation preset ID from Meshy's library. Only used when enable_animation "
            'is true; in that case it must be in [0, 696] (``0`` is the "Idle" preset) '
            "and is otherwise rejected with a 422. See "
            "https://docs.meshy.ai/en/api/animation-library for available action IDs."
        ),
    )
    enable_safety_checker: bool = Field(
        default=True,
        description=("If set to true, input data will be checked for safety before processing."),
    )
    geometry_resolution: Literal["standard", "2k"] | None = Field(
        default=None,
        description="Geometry resolution. Meshy-7 supports standard and 2k.",
    )
    ultra_mode: bool = Field(
        default=False,
        deprecated=True,
        description=(
            "Deprecated: use geometry_resolution='2k'. If both fields are provided, "
            "geometry_resolution takes precedence."
        ),
    )

    @model_validator(mode="after")
    def validate_rigging_and_texture(self) -> Self:
        validate_rigged_animation(self)
        validate_n1_text_texture(self)
        if self.mode == "full" and self.texture_model == "meshy-n1":
            reject_n1_quad_remesh(self)
        return self

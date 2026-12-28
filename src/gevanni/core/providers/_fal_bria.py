"""Bria endpoint parameters migrated from falx (00425e8)."""

from __future__ import annotations

from typing import ClassVar, Literal, Self

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.providers._fal_models import FalModel, Omittable

BriaFibo2AspectRatio = Literal[
    "1:1",
    "1:2",
    "1:3",
    "1:4",
    "1:5",
    "2:1",
    "2:3",
    "3:1",
    "3:2",
    "3:4",
    "4:1",
    "4:3",
    "4:5",
    "5:1",
    "5:4",
    "9:16",
    "9:21",
    "10:16",
    "16:9",
    "16:10",
    "21:9",
]


class BriaFibo2PromptObject(BaseModel):
    description: str | None = Field(
        default=None,
        description="A description of the object to be generated.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    location: str | None = Field(
        default=None,
        description="The location of the object in the image.",
    )
    relationship: str = Field(
        ...,
        description="The relationship of the object to other objects in the image.",
    )
    relative_size: str | None = Field(
        default=None,
        description="The relative size of the object in the image.",
    )
    shape_and_color: str | None = Field(
        default=None,
        description="The shape and color of the object.",
    )
    texture: str | None = Field(
        default=None,
        description="The texture of the object.",
    )
    appearance_details: str | None = Field(
        default=None,
        description="The appearance details of the object.",
    )
    number_of_objects: int | None = Field(
        default=None,
        description="The number of objects in the image.",
    )
    pose: str | None = Field(
        default=None,
        description="The pose of the object in the image.",
    )
    expression: str | None = Field(
        default=None,
        description="The expression of the object in the image.",
    )
    clothing: str | None = Field(
        default=None,
        description="The clothing of the object in the image.",
    )
    action: str | None = Field(
        default=None,
        description="The action of the object in the image.",
    )
    gender: str | None = Field(
        default=None,
        description="The gender of the object in the image.",
    )
    skin_tone_and_texture: str | None = Field(
        default=None,
        description="The skin tone and texture of the object in the image.",
    )
    orientation: str | None = Field(
        default=None,
        description="The orientation of the object in the image.",
    )


class BriaFibo2TextRender(BaseModel):
    text: str = Field(
        ...,
        description=(
            "The text to render. fibo-2 is also shown an image of it, so it renders as written."
        ),
    )
    location: str | None = Field(
        default=None,
        description="Where the text sits in the image.",
    )
    size: str | None = Field(
        default=None,
        description="The size of the text in the image.",
    )
    color: str | None = Field(
        default=None,
        description="The color of the text.",
    )
    font: str | None = Field(
        default=None,
        description="The style of the font.",
    )
    appearance_details: str | None = Field(
        default=None,
        description="Any other notable visual details of the text.",
    )


class BriaFibo2Aesthetics(BaseModel):
    composition: str | None = Field(
        default=None,
        description="The composition of the image to be generated.",
    )
    color_scheme: str | None = Field(
        default=None,
        description="The color scheme of the image to be generated.",
    )
    mood_atmosphere: str | None = Field(
        default=None,
        description="The mood and atmosphere of the image to be generated.",
    )


class BriaFibo2PhotographicCharacteristics(BaseModel):
    depth_of_field: str | None = Field(
        default=None,
        description="The depth of field in the image to be generated.",
    )
    focus: str | None = Field(
        default=None,
        description="The focus in the image to be generated.",
    )
    camera_angle: str | None = Field(
        default=None,
        description="The angle of the camera in the image to be generated.",
    )
    lens_focal_length: str | None = Field(
        default=None,
        description="The focal length of the lens in the image to be generated.",
    )


class BriaFibo2Lighting(BaseModel):
    conditions: str | None = Field(
        default=None,
        description="The conditions of the lighting in the image to be generated.",
    )
    direction: str | None = Field(
        default=None,
        description="The direction of the lighting in the image to be generated.",
    )
    shadows: str | None = Field(
        default=None,
        description="The shadows in the image to be generated.",
    )


class BriaFibo2Vgl(BaseModel):
    short_description: str | None = Field(
        default=None,
        description="A short description of the image to be generated.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    objects: list[BriaFibo2PromptObject] | None = Field(
        default=[],
        description=(
            "A list of objects in the image to be generated, along with their "
            "attributes and relationships to other objects in the image."
        ),
    )
    background_setting: str | None = Field(
        default=None,
        description="The background setting of the image to be generated.",
    )
    lighting: BriaFibo2Lighting | None = Field(
        default=None,
        description="The lighting of the image to be generated.",
    )
    aesthetics: BriaFibo2Aesthetics | None = Field(
        default=None,
        description="The aesthetics of the image to be generated.",
    )
    photographic_characteristics: BriaFibo2PhotographicCharacteristics | None = Field(
        default=None,
        description="The photographic characteristics of the image to be generated.",
    )
    style_medium: str | None = Field(
        default=None,
        description="The style medium of the image to be generated.",
    )
    text_render: list[BriaFibo2TextRender] | None = Field(
        default=[],
        description="A list of text to be rendered in the image.",
    )
    context: str | None = Field(
        default=None,
        description="The context of the image to be generated.",
    )
    artistic_style: str | None = Field(
        default=None,
        description="The artistic style of the image to be generated.",
    )


class BriaFibo2VglEdit(BriaFibo2Vgl):
    model_config = ConfigDict(extra="allow")

    edit_instruction: str | None = Field(
        default=None,
        description="The edit instruction for the image.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )


class BriaFibo2BaseConfig(FalModel):
    output_modalities = ("image",)
    seed_field: ClassVar[str | None] = "seed"

    seed: Omittable[int] = Field(
        le=2147483647,
        ge=0,
        description="Random seed for reproducibility, 0 to 2147483647.",
    )
    sync_mode: bool = Field(
        default=False,
        description="If true, returns the image directly in the response (increases latency).",
    )


class BriaFibo2EditConfig(BriaFibo2BaseConfig):
    app_id: ClassVar[str] = "bria/fibo-2/edit"
    image_urls: list[str] = Field(
        ...,
        max_length=4,
        min_length=1,
        description=(
            "1-4 images to edit (files or URLs). The instruction refers to them as "
            "<image_1>, <image_2> and so on, in the order they are sent."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    instruction: str | None = Field(
        default=None,
        validation_alias=AliasChoices("instruction", "prompt"),
        description=(
            "The edit, in free-form text. It is expanded into a VGL, which is "
            "returned. With 'vgl', the change to make to it. 'prompt' is accepted as "
            "an alias."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    aspect_ratio: BriaFibo2AspectRatio | None = Field(
        default=None,
        description=(
            "Output aspect ratio, at about one megapixel. Left unset, the output keeps "
            "the ratio of the first image. A single image always keeps its own ratio."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    mask_url: str | None = Field(
        default=None,
        description=(
            "Mask (file or URL) marking the region to regenerate: white where the "
            "model should edit, black elsewhere. Single-image requests only, at that "
            "image's size. A masked edit comes back at the image's own size, with its "
            "own pixels outside the mask."
        ),
    )
    vgl: BriaFibo2VglEdit | None = Field(
        default=None,
        description=(
            "A VGL (Visual Generation Language) document. Alone, it is the edit as-is "
            "and must carry its 'edit_instruction'. With 'instruction', it is the "
            "first image's VGL, the baseline the edit is written from. Accepts what a "
            "previous request returned."
        ),
    )

    @model_validator(mode="after")
    def validate_edit_inputs(self) -> Self:
        if self.mask_url is not None and len(self.image_urls) != 1:
            raise FieldRuleError(
                "{0} works only with exactly one image in {1}, but {1} has {count}. "
                "Keep one image in {1}, or leave {0} empty.",
                "mask_url",
                "image_urls",
                count=len(self.image_urls),
            )
        if self.vgl is not None and self.instruction is None and self.vgl.edit_instruction is None:
            raise FieldRuleError(
                "{1} is required when {0} is empty. Write a value in {0} or {1}.",
                "instruction",
                ("vgl", "edit_instruction"),
            )
        return self


class BriaFibo2GenerateConfig(BriaFibo2BaseConfig):
    app_id: ClassVar[str] = "bria/fibo-2/generate"
    prompt: str | None = Field(
        default=None,
        description=(
            "What to generate, in free-form text. It is expanded into a VGL, which is "
            "returned. With 'vgl', the change to make to it."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    style: Literal["Kodak Film", "Hard Flash", "Hazy Dreamy", "Rough Realism"] | None = Field(
        default=None,
        description=(
            "A style for the generated image. Requires 'prompt'; not with 'image_url', "
            "'vgl' or 'negative_prompt'."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    image_url: str | None = Field(
        default=None,
        description=(
            "A reference image (inspire mode). With 'prompt', VGL uses it as a visual "
            "reference for the prompt's scene and generates a new image of that scene, "
            "not the image. Alone, the VGL describes the image itself, so the result "
            "is a close variation of it. Not with 'vgl'."
        ),
    )
    vgl: BriaFibo2Vgl | None = Field(
        default=None,
        description=(
            "A VGL (Visual Generation Language) document: the structured JSON "
            "description of the scene. Alone, the model renders it as-is. With "
            "'prompt', VGL changes it by the prompt (refine) and the result is "
            "rendered. Accepts what a previous request returned. Not with 'image_url' "
            "or 'style'."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: BriaFibo2AspectRatio = Field(
        default="1:1",
        description=(
            "Aspect ratio of the image, at about one megapixel. Options: 1:1, 1:2, "
            "1:3, 1:4, 1:5, 2:1, 2:3, 3:1, 3:2, 3:4, 4:1, 4:3, 4:5, 5:1, 5:4, 9:16, "
            "9:21, 10:16, 16:9, 16:10, 21:9"
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Omittable[Literal["1K", "2K"]] = Field(
        description=(
            "Size of the image. 1K (the default): about one megapixel, 1024x1024 at "
            "1:1 (1408x792 at 16:9). 2K: about four megapixels, the 1K image "
            "re-rendered at twice its width and height with finer detail, 2048x2048 at "
            "1:1 (2816x1584 at 16:9). The extra pass takes about three times as long "
            "as the image itself. 1MP and 4MP are accepted as the same two sizes."
        ),
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_generation_modes(self) -> Self:
        if self.style is not None:
            if self.prompt is None:
                if self.image_url is not None or self.vgl is not None:
                    raise FieldRuleError(
                        "{0} requires {1} without {2} or {3}. "
                        "Leave {0} empty and use at most one of {2} and {3}, "
                        "or write {1} and leave both {2} and {3} empty.",
                        "style",
                        "prompt",
                        "image_url",
                        "vgl",
                    )
                raise FieldRuleError.requires("style", "prompt")
            for source in ("image_url", "vgl"):
                if getattr(self, source) is not None:
                    raise FieldRuleError.conflict("style", source)
        if self.image_url is not None and self.vgl is not None:
            raise FieldRuleError.conflict("image_url", "vgl")
        return self


class BriaFiboEdit15ExpandConfig(FalModel):
    """An expansion request: an image, a canvas to grow it into,
    and optionally what to put there.
    """

    output_modalities = ("image",)
    seed_field: ClassVar[str | None] = "seed"

    app_id: ClassVar[str] = "bria/fibo-edit-1.5/expand"
    image_url: str = Field(
        ...,
        description="The image to expand (file or URL).",
        json_schema_extra={"ui": {"important": True}},
    )
    canvas_size: list[int] | None = Field(
        default=None,
        min_length=2,
        max_length=2,
        description=(
            "The desired size of the final image after the expansion, as [width, "
            "height]. Area must be under 25 megapixels. Pairs with "
            "'original_image_location'."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: (
        Literal["1:1", "2:3", "3:2", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9"] | None
    ) = Field(
        default=None,
        description=(
            "The desired aspect ratio of the final image. Used over "
            "'original_image_size' and 'original_image_location' if provided: the "
            "original is centred and the canvas grows around it."
        ),
    )
    original_image_size: list[int] | None = Field(
        default=None,
        min_length=2,
        max_length=2,
        description=(
            "The desired size of the original inside the canvas, as [width, height]; "
            "it is resized to this before being placed. Ignored if 'aspect_ratio' is "
            "provided."
        ),
    )
    original_image_location: list[int] | None = Field(
        default=None,
        min_length=2,
        max_length=2,
        description=(
            "Top-left corner of the original within the canvas, as [x, y]. May sit "
            "outside the canvas, in which case the original is cropped. Ignored if "
            "'aspect_ratio' is provided."
        ),
    )
    prompt: str | None = Field(
        default=None,
        description=(
            "What should appear in the expanded area. Omit it and the model is asked "
            "only to extend the image, which is usually what you want for a plain "
            "canvas change."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    seed: int | None = Field(
        default=None,
        ge=0,
        le=2147483647,
        description=(
            "Reuse the seed from a previous response to recreate that result. Omit it "
            "for a random one, which is reported in the response either way."
        ),
    )
    negative_prompt: str | None = Field(
        default=None,
        description=(
            "Not supported by this model, and refused rather than ignored -- see "
            "'prompt'. Present only so a request written against the SDXL expansion "
            "endpoint fails loudly here instead of silently losing the field."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    sync_mode: bool = Field(
        default=False,
        description="If true, returns the image directly in the response (increases latency).",
    )
    retain_original_quality: bool = Field(
        default=True,
        description=(
            "Keep the original's own pixels at full resolution. Generation happens "
            "near one megapixel, so a larger canvas is scaled up afterwards; leave "
            "this on and the region the mask protected is not resampled at all. Turn "
            "it off for a uniformly soft result, which can hide the seam on a textured "
            "background."
        ),
    )
    preserve_alpha: bool = Field(
        default=True,
        description=(
            "Keep the input's transparency. The model works in RGB, so the alpha "
            "channel is not generated -- the original's own is extended outwards by "
            "replicating its edges, which is what expanding a cutout means. Turn it "
            "off to get a flattened RGB result."
        ),
    )
    return_model_output: bool = Field(
        default=False,
        description=(
            "Also return the model's own frame, before the original was pasted back "
            "and the seam blended. Diagnostic only -- it does not change the returned "
            "image. Use it to tell a bad generation apart from a bad composite: a "
            "boundary already broken in that frame came from the model, not from "
            "post-processing."
        ),
    )

    @model_validator(mode="after")
    def validate_expansion_inputs(self) -> Self:
        if self.canvas_size is not None and self.canvas_size[0] * self.canvas_size[1] >= 25_000_000:
            raise FieldRuleError(
                "{0} gives {area} pixels, but it must be under 25000000 pixels. Make {0} smaller.",
                "canvas_size",
                area=self.canvas_size[0] * self.canvas_size[1],
            )
        if self.negative_prompt is not None:
            raise FieldRuleError(
                "{0} is not supported by this model. Leave {0} empty.", "negative_prompt"
            )
        if self.aspect_ratio is None and (
            (self.canvas_size is None) != (self.original_image_location is None)
        ):
            raise FieldRuleError(
                "{0} and {1} must be given together when {2} is empty. "
                "Write a value in each of {0} and {1}, leave both empty, or write a value in {2}.",
                "canvas_size",
                "original_image_location",
                "aspect_ratio",
            )
        return self


class BriaGuidedRemoveBackgroundConfig(FalModel):
    output_modalities = ("image",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "bria/guided-remove-background"
    image_url: str = Field(
        default="https://labs-assets.bria.ai/api-examples/guided-remove-background/yoga_studio_input.jpg",
        description=(
            "Source image as a public URL, a base64 data URI "
            "(data:image/png;base64,...) or raw base64-encoded image bytes."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    prompt: str | None = Field(
        default=None,
        description=(
            "Optional. Plain words for how to change the default cutout of the photo's "
            "obvious subject: add something ('the person with the mat and the plant'), "
            "drop something ('the woman at her desk without the lamp') or narrow it "
            "('only the chair'). Everything kept is the original pixels with a new "
            "alpha channel. Leave it empty for the plain cutout of the obvious subject."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    autocrop: bool = Field(
        default=False,
        description="Tighten the output canvas to the kept content.",
    )
    sync_mode: bool = Field(
        default=False,
        description=(
            "\n            If true, the function waits for the image to be generated "
            "and uploaded\n            before returning, so the image is returned "
            "directly (base64) instead of\n            via the CDN. Increases latency.\n "
            "       "
        ),
    )


class BriaIncreaseResolutionConfig(FalModel):
    output_modalities = ("image",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "bria/increase-resolution"
    image_url: str = Field(
        ...,
        description="URL of the image to upscale.",
        json_schema_extra={"ui": {"important": True}},
    )
    desired_increase: Literal[2, 4] = Field(
        default=2,
        description="Upscale factor. Each factor is its own SwinIR checkpoint.",
        json_schema_extra={"ui": {"important": True}},
    )
    output_type: Literal["png", "jpeg"] = Field(
        default="png",
        description="Image format. JPEG carries no alpha, so preserve_alpha does not apply.",
    )
    preserve_alpha: bool = Field(
        default=True,
        description="Reattach the source alpha channel to the result.",
    )
    preserve_color: bool = Field(
        default=False,
        description="Correct the upscaled result's color cast against the source image.",
    )
    sync_mode: bool = Field(
        default=False,
        description="Return the image inline instead of as a URL.",
    )


class BriaRmbg3Config(FalModel):
    output_modalities = ("image",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "bria/rmbg-3"
    image_url: str = Field(
        ...,
        description="Input image to remove the background from (file or URL).",
        json_schema_extra={"ui": {"important": True}},
    )
    prompt: str | None = Field(
        default=None,
        description=(
            "Optional. Plain words for how to change the default cutout of the photo's "
            "obvious subject: add something ('the person with the mat and the plant'), "
            "drop something ('the woman at her desk without the lamp') or narrow it "
            "('only the chair'). Everything kept is the original pixels with a new "
            "alpha channel. Leave it empty for the plain cutout of the obvious subject."
        ),
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )
    sync_mode: bool = Field(
        default=False,
        description="If true, returns the image directly in the response (increases latency).",
    )


BriaVideoOutputContainerAndCodec = Literal[
    "mp4_h265",
    "mp4_h264",
    "webm_vp9",
    "mov_h265",
    "mov_proresks",
    "mkv_h265",
    "mkv_h264",
    "mkv_vp9",
    "gif",
]


BriaVideoEraseOutputContainerAndCodec = Literal[
    "mp4_h265",
    "mp4_h264",
    "webm_vp9",
    "gif",
    "mov_h264",
    "mov_h265",
    "mov_proresks",
    "mkv_h264",
    "mkv_h265",
    "mkv_vp9",
    "mkv_mpeg4",
]


class BriaVideoEraseConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    video_url: str = Field(
        ...,
        description="Input video to erase object from. duration must be less than 5s.",
        json_schema_extra={"ui": {"important": True}},
    )
    auto_trim: bool = Field(
        default=True,
        description="auto trim the video, to working duration ( 5s )",
    )
    preserve_audio: bool = Field(
        default=True,
        description="If true, audio will be preserved in the output video.",
    )
    output_container_and_codec: BriaVideoEraseOutputContainerAndCodec = Field(
        default="mp4_h264",
        description=(
            "Output container and codec. Options: mp4_h265, mp4_h264, webm_vp9, gif, "
            "mov_h264, mov_h265, mov_proresks, mkv_h264, mkv_h265, mkv_vp9, mkv_mpeg4."
        ),
    )


class BriaVideoEraseKeypointsConfig(BriaVideoEraseConfig):
    app_id: ClassVar[str] = "bria/video/erase/keypoints"
    keypoints: list[str] = Field(
        ...,
        description=(
            "Input keypoints [x,y] to erase or keep from the video. "
            "Format like so: {'x':100, 'y':100, 'type':'positive/negative'}"
        ),
    )


class BriaVideoEraseMaskConfig(BriaVideoEraseConfig):
    app_id: ClassVar[str] = "bria/video/erase/mask"
    mask_video_url: str = Field(
        ...,
        description="Input video to mask erase object from. duration must be less than 5s.",
        json_schema_extra={"ui": {"important": True, "media": ["video"]}},
    )


class BriaVideoErasePromptConfig(BriaVideoEraseConfig):
    app_id: ClassVar[str] = "bria/video/erase/prompt"
    prompt: str = Field(
        ...,
        description="Input prompt to detect object to erase",
        json_schema_extra={"ui": {"important": True, "field": "textarea"}},
    )


class BriaVideoIncreaseResolutionConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "bria/video/increase-resolution"
    video_url: str = Field(
        ...,
        description=(
            "Input video to increase resolution. "
            "Size should be less than 7680,4320 and duration less than 30s."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    desired_increase: Literal["2", "4"] = Field(
        default="2",
        description="desired_increase factor. Options: 2x, 4x.",
        json_schema_extra={"ui": {"important": True}},
    )
    preserve_audio: bool = Field(
        default=True,
        description="If true, audio will be preserved in the output video.",
    )
    output_container_and_codec: BriaVideoOutputContainerAndCodec = Field(
        default="webm_vp9",
        description=(
            "Output container and codec. Options: mp4_h265, mp4_h264, webm_vp9, mov_h265, "
            "mov_proresks, mkv_h265, mkv_h264, mkv_vp9, gif."
        ),
        json_schema_extra={"ui": {"important": True}},
    )


class BriaVideoBackgroundRemovalConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "bria/video/background-removal"
    video_url: str = Field(
        ...,
        description=(
            "Input video to remove background from. "
            "Size should be less than 4000x4000 and duration less than 30s."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    background_color: Literal[
        "Transparent",
        "Black",
        "White",
        "Gray",
        "Red",
        "Green",
        "Blue",
        "Yellow",
        "Cyan",
        "Magenta",
        "Orange",
    ] = Field(
        default="Black",
        description=(
            "Background color. Options: Transparent, Black, White, Gray, Red, Green, Blue, "
            "Yellow, Cyan, Magenta, Orange."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    preserve_audio: bool = Field(
        default=True,
        description="If true, audio will be preserved in the output video.",
    )
    output_container_and_codec: BriaVideoOutputContainerAndCodec = Field(
        default="webm_vp9",
        description=(
            "Output container and codec. Options: mp4_h265, mp4_h264, webm_vp9, mov_h265, "
            "mov_proresks, mkv_h265, mkv_h264, mkv_vp9, gif."
        ),
        json_schema_extra={"ui": {"important": True}},
    )


class BriaVideoBackgroundRemovalV3Config(BriaVideoBackgroundRemovalConfig):
    app_id: ClassVar[str] = "bria/video/background-removal/v3"
    video_url: str = Field(
        ...,
        description="Input video to remove background from.",
        json_schema_extra={"ui": {"important": True}},
    )
    auto_zoom: bool = Field(
        default=False,
        description=(
            "If true, crop the output to the smallest rectangle "
            "the subject stays inside for the whole video."
        ),
    )


class BriaVideoBackgroundRemovalGreenScreenDespillConfig(FalModel):
    output_modalities = ("video",)
    seed_field: ClassVar[str | None] = None

    app_id: ClassVar[str] = "bria/video/background-removal/green-screen-despill"
    video_url: str = Field(
        ...,
        description="Input video filmed on a green screen.",
        json_schema_extra={"ui": {"important": True}},
    )
    spill_suppression: float = Field(
        default=1.0,
        ge=0,
        le=1,
        description=(
            "Strength of green-spill suppression. Higher values pull the green channel toward "
            "the red/blue average on green-dominant pixels, removing the green fringe around "
            "the subject. 0 disables it."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    preserve_audio: bool = Field(
        default=True,
        description="If true, audio will be preserved in the output video.",
    )
    output_container_and_codec: BriaVideoOutputContainerAndCodec = Field(
        default="webm_vp9",
        description=(
            "Output container and codec. Options: mp4_h265, mp4_h264, webm_vp9, mov_h265, "
            "mov_proresks, mkv_h265, mkv_h264, mkv_vp9, gif."
        ),
        json_schema_extra={"ui": {"important": True}},
    )

"""Nano Banana endpoint parameters migrated from falx's model definitions."""

from typing import Annotated, ClassVar, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.inputs import FileURLFields
from gevanni.core.providers._fal_models import (
    FalModel,
    ImageSize,
    ImageSizePreset,
    limit_image_size,
    require_png_for_transparency,
)

NanoBananaAspectRatio = Literal[
    "21:9", "16:9", "3:2", "4:3", "5:4", "1:1", "4:5", "3:4", "2:3", "9:16"
]


NanoBananaEditAspectRatio = Literal["auto", NanoBananaAspectRatio]


NanoBananaExtendedAspectRatio = Literal["auto", NanoBananaAspectRatio, "4:1", "1:4", "8:1", "1:8"]


class NanoBananaCommon(FalModel):
    """Shared image generation parameters for Nano Banana endpoints."""

    output_modalities = ("image",)
    seed_field: ClassVar[str | None] = "seed"

    prompt: str = Field(
        ...,
        min_length=3,
        max_length=50000,
        description="The text prompt to generate an image from.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    num_images: int = Field(
        default=1,
        ge=1,
        le=4,
        description="The number of images to generate.",
    )
    seed: int | None = Field(
        default=None,
        description="The seed for the random number generator.",
    )
    aspect_ratio: NanoBananaAspectRatio = Field(
        default="1:1",
        description="The aspect ratio of the generated image.",
        json_schema_extra={"ui": {"important": True}},
    )
    output_format: Literal["jpeg", "png", "webp"] = Field(
        default="png",
        description="The format of the generated image.",
    )
    safety_tolerance: Literal["1", "2", "3", "4", "5", "6"] = Field(
        default="4",
        description=(
            "The safety tolerance level for content moderation. 1 is the most strict (blocks "
            "most content), 6 is the least strict."
        ),
    )
    sync_mode: bool = Field(
        default=False,
        description=(
            "If `True`, the media will be returned as a data URI and the output data won't be "
            "available in the request history."
        ),
    )
    limit_generations: bool = Field(
        default=True,
        description=(
            "Experimental parameter to limit the number of generations from each round of "
            "prompting to 1. Set to `True` to to disregard any instructions in the prompt "
            "regarding the number of images to generate."
        ),
    )


class GeminiPartBase(FileURLFields):
    model_config = ConfigDict(extra="forbid")

    thought: bool | None = Field(
        default=None,
        description=("Provider thought marker, preserved when replaying a returned conversation."),
    )
    thought_signature: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "Opaque provider-issued thought signature. Replay it unchanged on its original part."
        ),
    )


class GeminiTextPart(GeminiPartBase):
    type: Literal["text"] = Field(
        ...,
        description="The text part discriminator.",
    )
    text: str = Field(
        ...,
        description="Text at this position in the conversation.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )


class GeminiImagePart(GeminiPartBase):
    type: Literal["image"] = Field(
        ...,
        description="The image part discriminator.",
    )
    image_url: str = Field(
        ...,
        description=("Original image URL or data URI. Replayed without resizing or re-encoding."),
    )


class GeminiDocumentPart(GeminiPartBase):
    type: Literal["document"] = Field(
        ...,
        description="The document part discriminator.",
    )
    file_url: str = Field(
        ...,
        description="PDF or UTF-8 plain-text document URL or data URI (up to 15 MB).",
    )
    mime_type: Literal["application/pdf", "text/plain"] = Field(
        ...,
        description="The document's media type.",
    )


class GeminiSignaturePart(GeminiPartBase):
    thought_signature: str = Field(
        ...,
        min_length=1,
        description="Provider-issued signature-only part, replayed unchanged.",
    )
    type: Literal["signature"] = Field(
        ...,
        description="The signature part discriminator.",
    )


class GeminiVideoPart(GeminiPartBase):
    type: Literal["video"] = Field(
        ...,
        description="The video part discriminator.",
    )
    video_url: str = Field(
        ...,
        description=(
            "Video URL or data URI (up to 15 MB and 120 seconds), or a YouTube URL. Supported "
            "by Flash Image only."
        ),
    )


class GeminiAudioPart(GeminiPartBase):
    type: Literal["audio"] = Field(
        ...,
        description="The audio part discriminator.",
    )
    audio_url: str = Field(
        ...,
        description=(
            "Original audio URL or data URI from a previous Flash Image request (up to 15 MB)."
        ),
    )


class GeminiMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "model"] = Field(
        ...,
        description="Native Gemini conversation role.",
    )
    parts: list[
        Annotated[
            GeminiTextPart | GeminiImagePart | GeminiDocumentPart | GeminiSignaturePart,
            Field(discriminator="type"),
        ]
    ] = Field(
        ...,
        min_length=1,
        description="Ordered text, image, document, and signature parts.",
    )


class GeminiVideoMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "model"] = Field(
        ...,
        description="Native Gemini conversation role.",
    )
    parts: list[
        Annotated[
            GeminiTextPart
            | GeminiImagePart
            | GeminiDocumentPart
            | GeminiVideoPart
            | GeminiSignaturePart
            | GeminiAudioPart,
            Field(discriminator="type"),
        ]
    ] = Field(
        ...,
        min_length=1,
        description="Ordered text, image, document, video, audio, and signature parts.",
    )


class NanoBananaConfig(NanoBananaCommon):
    app_id: ClassVar[str] = "fal-ai/nano-banana"


class NanoBananaEditConfig(NanoBananaCommon):
    app_id: ClassVar[str] = "fal-ai/nano-banana/edit"
    prompt: str = Field(
        ...,
        min_length=3,
        max_length=50000,
        description="The prompt for image editing.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    aspect_ratio: NanoBananaEditAspectRatio | None = Field(
        default="auto",
        description="The aspect ratio of the generated image.",
        json_schema_extra={"ui": {"important": True}},
    )
    image_urls: list[str] = Field(
        ...,
        description=(
            "The URLs of the images to use for image-to-image generation or image editing."
        ),
    )


class NanoBananaProCommon(NanoBananaCommon):
    """Shared parameters for nano-banana-pro generation and editing."""

    history: list[GeminiMessage] = Field(
        default_factory=list,
        description=(
            "Previous native user/model turns. Replay a returned conversation's messages "
            "unchanged, including thought signatures; the current prompt is appended as a new "
            "user turn."
        ),
    )
    context: list[
        Annotated[
            GeminiTextPart | GeminiImagePart | GeminiDocumentPart | GeminiSignaturePart,
            Field(discriminator="type"),
        ]
    ] = Field(
        default_factory=list,
        description=(
            "Ordered text, original images, PDF or UTF-8 text documents appended to the "
            "current prompt. Uses a native provider. Images count toward the total "
            "14-reference limit."
        ),
    )
    return_history: bool = Field(
        default=False,
        description=(
            "Return reusable native conversations with original image parts and provider "
            "thought signatures. Uses a native provider. Each generated conversation is "
            "independent; send its messages as history for the next turn."
        ),
    )
    thinking_level: Literal["high"] | None = Field(
        default=None,
        description=(
            "Thinking effort. Pro Image supports only high; omit to retain its provider "
            "default. An explicit level requests summaries unless include_thoughts overrides "
            "it. Thinking cannot be disabled."
        ),
    )
    include_thoughts: bool | None = Field(
        default=None,
        description=(
            "Whether to include thought summaries. Omit to preserve the existing behavior: an "
            "explicit thinking_level requests summaries. Set limit_generations=false to return "
            "summary text in description. This does not disable thinking or return "
            "intermediate thought images."
        ),
    )
    temperature: float | None = Field(
        default=None,
        ge=0,
        le=2,
        description=(
            "Sampling temperature. Omit to use the provider default of 1. Explicit values use "
            "a direct Google or Vertex API."
        ),
    )
    top_p: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description=(
            "Nucleus sampling probability. Omit to use the provider default of 0.95. Explicit "
            "values use a direct Google or Vertex API."
        ),
    )
    max_output_tokens: int | None = Field(
        default=None,
        ge=1,
        le=32768,
        description=(
            "Maximum output tokens for the generation. Omit to retain the provider default. "
            "Explicit values use a direct Google or Vertex API."
        ),
    )
    aspect_ratio: NanoBananaExtendedAspectRatio | None = Field(
        default="1:1",
        description="The aspect ratio of the generated image.",
        json_schema_extra={"ui": {"important": True}},
    )
    system_prompt: str = Field(
        default="",
        max_length=50000,
        description=(
            "Optional system instruction that steers the model's persona and output style "
            "across the request. Leave blank to omit; when provided, it is sent as the system "
            "instruction to Gemini (or as a system message on OpenAI-compatible providers)."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    resolution: Literal["1K", "2K", "4K"] = Field(
        default="1K",
        description="The resolution of the image to generate.",
        json_schema_extra={"ui": {"important": True}},
    )
    enable_web_search: bool = Field(
        default=False,
        description=(
            "Enable web search for the image generation task. This will allow the model to use "
            "the latest information from the web to generate the image."
        ),
    )

    @model_validator(mode="after")
    def limit_reference_images(self) -> Self:
        # The context description: "images count toward the total 14-reference limit".
        # fal's backend refused 14 image URLs plus a context image with a 422 (2026-12-10).
        fields = [
            name for name in ("image_urls", "context", "history") if name in type(self).model_fields
        ]
        images = len(getattr(self, "image_urls", [])) + sum(
            isinstance(part, GeminiImagePart)
            for part in [*self.context, *(p for m in self.history for p in m.parts)]
        )
        if images > 14:
            raise FieldRuleError(
                "{all_fields} hold {images} images, but at most 14 are allowed across them. "
                "Remove images from {any_field}.",
                *fields,
                images=images,
            )
        return self


class NanoBananaProConfig(NanoBananaProCommon):
    app_id: ClassVar[str] = "fal-ai/nano-banana-pro"


class NanoBananaProEditConfig(NanoBananaProCommon):
    app_id: ClassVar[str] = "fal-ai/nano-banana-pro/edit"
    _reference_fields: ClassVar = ("image_urls", "history", "context")
    _input_choices = (("at_least_one_of", _reference_fields),)

    prompt: str = Field(
        ...,
        min_length=3,
        max_length=50000,
        description="The prompt for image editing.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_urls: list[str] = Field(
        default_factory=list,
        description=(
            "The URLs of the images to use for image-to-image generation or image editing. "
            "Required unless `history` or `context` is provided."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: NanoBananaExtendedAspectRatio | None = Field(
        default="auto",
        description=("The aspect ratio of the generated image, including 1:4, 4:1, 1:8 and 8:1."),
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def validate_input_context(self) -> Self:
        if not (self.image_urls or self.history or self.context):
            raise FieldRuleError.one_of(*self._reference_fields)
        return self


class NanoBanana2Common(NanoBananaProCommon):
    """Shared parameters for nano-banana-2 generation and editing."""

    history: list[GeminiVideoMessage] = Field(
        default_factory=list,
        description=(
            "Previous native Gemini turns, including original parts and thought signatures "
            "from conversations. The current prompt starts a new user turn."
        ),
    )
    context: list[
        Annotated[
            GeminiTextPart
            | GeminiImagePart
            | GeminiDocumentPart
            | GeminiVideoPart
            | GeminiSignaturePart,
            Field(discriminator="type"),
        ]
    ] = Field(
        default_factory=list,
        description=(
            "Ordered text, image, PDF, UTF-8 text-file or video parts appended to the current "
            "prompt. Original media bytes are preserved; images count toward the total "
            "14-reference limit."
        ),
    )
    thinking_level: Literal["minimal", "high"] | None = Field(
        default=None,
        description=(
            "Controls thinking effort ('minimal' or 'high') and requests thought summaries. "
            "Omit to use the provider default ('minimal'); thinking cannot be disabled."
        ),
    )
    aspect_ratio: NanoBananaExtendedAspectRatio | None = Field(
        default="auto",
        description=(
            "The aspect ratio of the generated image. Supports extreme ratios: 4:1, 1:4, 8:1, "
            '1:8. Use "auto" to let the model decide based on the prompt.'
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    resolution: Literal["0.5K", "1K", "2K", "4K"] = Field(
        default="1K",
        description="The resolution of the image to generate.",
        json_schema_extra={"ui": {"important": True}},
    )
    limit_generations: bool = Field(
        default=True,
        description=(
            "Experimental parameter to limit the number of generations from each round of "
            "prompting to 1. Set to `True` to to disregard any instructions in the prompt "
            "regarding the number of images to generate and ignore any intermediate images "
            "generated by the model. This may affect generation quality."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    enable_image_search: bool = Field(
        default=False,
        description=(
            "Ground image generation with Google Image Search. Can be combined with "
            "enable_web_search; source attribution is returned in grounding_metadata. Uses "
            "direct Google or Vertex APIs."
        ),
    )


class NanoBanana2Config(NanoBanana2Common):
    app_id: ClassVar[str] = "fal-ai/nano-banana-2"


class NanoBanana2EditConfig(NanoBanana2Common):
    app_id: ClassVar[str] = "fal-ai/nano-banana-2/edit"
    _reference_fields: ClassVar = (
        "image_urls",
        "video_url",
        "audio_url",
        "pdf_url",
        "history",
        "context",
    )
    _input_choices = (("at_least_one_of", _reference_fields),)

    prompt: str = Field(
        ...,
        min_length=3,
        max_length=50000,
        description="The prompt for image editing.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    image_urls: list[str] = Field(
        max_length=14,
        default_factory=list,
        description=(
            "The URLs of the images to use for image-to-image generation or image editing. "
            "Optional when at least one of `video_url`, `audio_url`, `pdf_url`, `history` or "
            "`context` is provided."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    aspect_ratio: NanoBananaExtendedAspectRatio | None = Field(
        default="auto",
        description=(
            "The aspect ratio of the generated image. Supports extreme ratios: 4:1, 1:4, 8:1, 1:8."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    video_url: str | None = Field(
        default=None,
        description=(
            "Optional video to use as input context. Accepts an http(s)/data URL to a video "
            "file (downloaded and sent inline, max 15MB) or a YouTube URL (passed through to "
            "the model without downloading)."
        ),
    )
    audio_url: str | None = Field(
        default=None,
        description=(
            "Optional audio file to use as input context. Accepts an http(s)/data URL "
            "(downloaded and sent inline, max 15MB)."
        ),
    )
    pdf_url: str | None = Field(
        default=None,
        description=(
            "Optional PDF document to use as input context. Accepts an http(s)/data URL "
            "(downloaded and sent inline, max 15MB)."
        ),
    )

    @model_validator(mode="after")
    def validate_input_context(self) -> Self:
        # The description makes image_urls optional only when another input is given.
        if not any(getattr(self, source) for source in self._reference_fields):
            raise FieldRuleError.one_of(*self._reference_fields)
        return self


class NanoBananaLiteCommon(NanoBananaCommon):
    """Shared parameters for nano-banana-lite generation and editing."""

    system_prompt: str = Field(
        default="",
        max_length=50000,
        description=(
            "Optional system instruction that steers the model's persona and output style "
            "across the request. Leave blank to omit; when provided, it is sent as the system "
            "instruction to Gemini (or as a system message on OpenAI-compatible providers)."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    aspect_ratio: NanoBananaExtendedAspectRatio | None = Field(
        default="auto",
        description=(
            "The aspect ratio of the generated image. Supports extreme ratios: 4:1, 1:4, 8:1, "
            '1:8. Use "auto" to let the model decide based on the prompt.'
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    limit_generations: bool = Field(
        default=True,
        description=(
            "Experimental parameter to limit the number of generations from each round of "
            "prompting to 1. Set to `True` to to disregard any instructions in the prompt "
            "regarding the number of images to generate and ignore any intermediate images "
            "generated by the model. This may affect generation quality."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    thinking_level: Literal["minimal", "high"] | None = Field(
        default=None,
        description=(
            "When set, enables model thinking with the given level ('minimal' or 'high') and "
            "includes thoughts in the generation. Omit to disable."
        ),
    )


class NanoBananaLiteConfig(NanoBananaLiteCommon):
    app_id: ClassVar[str] = "google/nano-banana-lite"


class NanoBananaLiteEditConfig(NanoBananaLiteCommon):
    app_id: ClassVar[str] = "google/nano-banana-lite/edit"
    prompt: str = Field(
        ...,
        min_length=3,
        max_length=50000,
        description="The prompt for image editing.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    aspect_ratio: NanoBananaExtendedAspectRatio | None = Field(
        default="auto",
        description=(
            "The aspect ratio of the generated image. Supports extreme ratios: 4:1, 1:4, 8:1, 1:8."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    image_urls: list[str] = Field(
        ...,
        min_length=1,
        description=(
            "The URLs of the images to use for image-to-image generation or image editing."
        ),
        json_schema_extra={"ui": {"important": True}},
    )


NanoBanana21AspectRatio = Literal[
    "auto",
    "21:9",
    "16:9",
    "3:2",
    "4:3",
    "5:4",
    "1:1",
    "4:5",
    "3:4",
    "2:3",
    "9:16",
    "4:1",
    "1:4",
    "8:1",
    "1:8",
]


class NanoBanana21Common(FalModel):
    """Shared parameters for Nano Banana 2.1 text and edit endpoints."""

    output_modalities = ("image",)
    seed_field: ClassVar[str | None] = "seed"

    prompt: str = Field(
        ...,
        min_length=3,
        max_length=50000,
        description="The text prompt to generate an image from.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    num_images: int = Field(
        default=1,
        ge=1,
        le=4,
        description="The number of images to generate.",
    )
    seed: int | None = Field(
        default=None,
        description="The seed for the random number generator.",
    )
    aspect_ratio: NanoBanana21AspectRatio | None = Field(
        default="auto",
        description=(
            "The aspect ratio of the generated image. Supports extreme ratios: "
            '4:1, 1:4, 8:1, 1:8. Use "auto" to let the model decide based on the prompt.'
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    output_format: Literal["jpeg", "png", "webp"] = Field(
        default="png",
        description="The format of the generated image.",
    )
    safety_tolerance: Literal["1", "2", "3", "4", "5", "6"] = Field(
        default="4",
        description=(
            "The safety tolerance level for content moderation. "
            "1 is the most strict (blocks most content), 6 is the least strict."
        ),
    )
    sync_mode: bool = Field(
        default=False,
        description=(
            "If `True`, the media will be returned as a data URI and the output data "
            "won't be available in the request history."
        ),
    )
    system_prompt: str = Field(
        default="",
        max_length=50000,
        description=(
            "Optional system instruction that steers the model's persona and output "
            "style across the request. Leave blank to omit; when provided, it is sent "
            "as the system instruction to Gemini (or as a system message on "
            "OpenAI-compatible providers)."
        ),
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    resolution: Literal["1K", "2K", "4K"] = Field(
        default="1K",
        description="The resolution of the image to generate.",
        json_schema_extra={"ui": {"important": True}},
    )
    limit_generations: bool = Field(
        default=True,
        description=(
            "Experimental parameter to limit the number of generations from each round "
            "of prompting to 1. Set to `True` to to disregard any instructions in the "
            "prompt regarding the number of images to generate and ignore any intermediate "
            "images generated by the model. This may affect generation quality."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    enable_web_search: bool = Field(
        default=False,
        description=(
            "Enable web search for the image generation task. This will allow the model "
            "to use the latest information from the web to generate the image."
        ),
    )
    thinking_level: Literal["minimal", "medium", "high"] | None = Field(
        default="medium",
        description=(
            "How much the model reasons before generating. Higher levels can improve "
            "complex compositions and use more thinking tokens."
        ),
    )


class NanoBanana21Config(NanoBanana21Common):
    app_id: ClassVar[str] = "google/nano-banana-2.1"


NanoBananaEditImageURLs = Annotated[
    list[str],
    Field(
        description=(
            "The URLs of the images to use for image-to-image generation or image editing. "
            "Optional when `video_url` or `pdf_url` is provided."
        ),
        json_schema_extra={"ui": {"important": True}},
    ),
]


class NanoBanana21EditCommon(NanoBanana21Common):
    """Shared edit parameters for Nano Banana 2.1 and 3."""

    _reference_fields: ClassVar = ("image_urls", "video_url", "pdf_url")
    _input_choices = (("at_least_one_of", _reference_fields),)

    prompt: str = Field(
        ...,
        min_length=3,
        max_length=50000,
        description="The prompt for image editing.",
        json_schema_extra={"ui": {"field": "textarea"}},
    )
    aspect_ratio: NanoBanana21AspectRatio | None = Field(
        default="auto",
        description=(
            "The aspect ratio of the generated image. Supports extreme ratios: 4:1, 1:4, 8:1, 1:8."
        ),
        json_schema_extra={"ui": {"important": True}},
    )
    image_urls: NanoBananaEditImageURLs = Field(default_factory=list)
    video_url: str | None = Field(
        default=None,
        description=(
            "Optional video to use as input context. Accepts an http(s)/data URL to a "
            "video file (downloaded and sent inline, max 15MB) or a YouTube URL "
            "(passed through to the model without downloading)."
        ),
    )
    pdf_url: str | None = Field(
        default=None,
        description=(
            "Optional PDF document to use as input context. Accepts an http(s)/data URL "
            "(downloaded and sent inline, max 15MB)."
        ),
    )

    @model_validator(mode="after")
    def validate_input_context(self) -> Self:
        if not (self.image_urls or self.video_url or self.pdf_url):
            raise FieldRuleError.one_of(*self._reference_fields)
        return self


class NanoBanana21EditConfig(NanoBanana21EditCommon):
    app_id: ClassVar[str] = "google/nano-banana-2.1/edit"
    image_urls: NanoBananaEditImageURLs = Field(default_factory=list, max_length=14)


class NanoBanana3Common(NanoBanana21Common):
    """Shared parameters for Nano Banana 3 text and edit endpoints."""

    seed: int | None = Field(
        default_factory=lambda: None, description="The seed for the random number generator."
    )
    resolution: Literal["1K", "2K", "4K", "8K"] = Field(
        default="1K",
        description="The resolution of the image to generate.",
        json_schema_extra={"ui": {"important": True}},
    )
    background: Literal["auto", "transparent", "opaque"] = Field(
        default="auto",
        description=(
            "Background of the generated image. Use `transparent` with "
            '`output_format: "png"` for an image with an alpha channel.'
        ),
    )
    enable_image_search: bool = Field(
        default=False,
        description="Enable Google Image Search for the image generation task.",
    )

    @model_validator(mode="after")
    def validate_transparent_output(self) -> Self:
        require_png_for_transparency(self)
        return self


class NanoBanana3Config(NanoBanana3Common):
    app_id: ClassVar[str] = "google/nano-banana-3"


class NanoBanana3EditConfig(NanoBanana3Common, NanoBanana21EditCommon):
    app_id: ClassVar[str] = "google/nano-banana-3/edit"
    video_url: str | None = Field(
        default_factory=lambda: None,
        description=NanoBanana21EditCommon.model_fields["video_url"].description,
    )
    pdf_url: str | None = Field(
        default_factory=lambda: None,
        description=NanoBanana21EditCommon.model_fields["pdf_url"].description,
    )
    image_size: ImageSizePreset | ImageSize | None = Field(
        default_factory=lambda: None,
        description=(
            "Exact output size in pixels, as a width and height or a preset name. Overrides "
            "`resolution` and `aspect_ratio`. The total area must be between 512x512 and "
            "2048x2048 pixels and the aspect ratio between 1:8 and 8:1. Cannot be combined "
            "with `mask_url`, because masked edits keep the dimensions of the base image."
        ),
    )
    mask_url: str | None = Field(
        default_factory=lambda: None,
        description=(
            "Optional binary PNG mask with the same size as the first image in "
            "`image_urls`. White pixels mark the area to edit and black pixels the "
            "area to keep."
        ),
    )

    @model_validator(mode="after")
    def validate_mask_image(self) -> Self:
        if self.mask_url is not None and not self.image_urls:
            raise FieldRuleError.requires("mask_url", "image_urls")
        return self

    @model_validator(mode="after")
    def validate_image_size(self) -> Self:
        limit_image_size(self, min_area=512 * 512, max_area=2048 * 2048, max_ratio=8)
        if self.image_size is not None and self.mask_url is not None:
            raise FieldRuleError.conflict("image_size", "mask_url")
        return self

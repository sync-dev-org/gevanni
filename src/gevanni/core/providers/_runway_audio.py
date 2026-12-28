"""Runway audio request models and their input rules."""

import re
from typing import Annotated, ClassVar, Literal

from pydantic import ConfigDict, Field, model_validator

from gevanni.core.errors import FieldRuleError
from gevanni.core.models import Model
from gevanni.core.providers._runway_eleven import (
    CustomTextToSpeechVoice,
    RunwayPresetVoice,
    UnitNumber,
)
from gevanni.core.providers._runway_models import (
    AudioURI,
    ImageURI,
    RunwayModel,
    Seed,
    VideoURI,
    VisualPrompt,
)

PrimaryText = Annotated[
    str, Field(json_schema_extra={"ui": {"important": True, "field": "textarea"}})
]
Textarea = Annotated[str, Field(json_schema_extra={"ui": {"field": "textarea"}})]
RateAdjustment = Annotated[int, Field(ge=-50, le=100)]
PitchAdjustment = Annotated[int, Field(ge=-12, le=12)]
LanguageCode = Annotated[str, Field(min_length=2, max_length=16)]
SpeechVoice = Annotated[
    RunwayPresetVoice | CustomTextToSpeechVoice,
    Field(discriminator="type", json_schema_extra={"ui": {"important": True}}),
]
SeedAudioPrompt = Annotated[PrimaryText, Field(min_length=1, max_length=2048)]
FishAudioPrompt = Annotated[PrimaryText, Field(min_length=1, max_length=5000)]
FishVoiceName = Literal["sarah", "adrian", "selene", "ethan", "hannah", "jordan", "laura"]


class _SeedAudioOutput(RunwayModel):
    outputFormat: Literal["wav", "mp3", "ogg_opus"] = Field(default_factory=lambda: None)
    sampleRate: Literal[8000, 16000, 24000, 32000, 44100, 48000] = Field(
        default_factory=lambda: None, json_schema_extra={"type": "number"}
    )


class _SeedAudioVoice(Model):
    model_config = ConfigDict(strict=True)

    type: Literal["reference-audio"]
    audioUri: AudioURI


class _SeedAudioVoiceAllowingExtraFields(_SeedAudioVoice):
    model_config = ConfigDict(extra="allow")


class _SeedAudioControls(_SeedAudioOutput):
    speechRate: RateAdjustment = Field(default_factory=lambda: None)
    loudnessRate: RateAdjustment = Field(default_factory=lambda: None)
    pitchRate: PitchAdjustment = Field(default_factory=lambda: None)


class SeedSoundEffect(_SeedAudioControls):
    endpoint = "sound_effect"
    model_name = "seed_audio"

    promptText: SeedAudioPrompt
    referenceAudios: list[AudioURI] = Field(
        default_factory=lambda: None,
        max_length=3,
        description="Refer to the clips in promptText as @Audio1, @Audio2, and @Audio3 in order.",
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def _reference_audio_tags(self):
        if self.referenceAudios:
            tags = re.findall(r"@Audio[0-9]+\b", self.promptText)
            expected = [f"@Audio{index}" for index in range(1, len(self.referenceAudios) + 1)]
            if list(dict.fromkeys(tags)) != expected:
                raise FieldRuleError(
                    "{0} must identify every clip in {1} in order. Use {tags} in {0}.",
                    "promptText",
                    "referenceAudios",
                    tags=", ".join(expected),
                )
        return self


class _Mirelo(RunwayModel):
    seed_field = "seed"

    negativePrompt: Textarea = Field(default_factory=lambda: None, min_length=1, max_length=1000)
    numVariants: int = Field(default=1, ge=1, le=4)
    format: Literal["mp3", "wav"] = "mp3"
    seed: Seed = Field(default_factory=lambda: None)


class _MireloSoundEffect(_Mirelo):
    promptText: PrimaryText = Field(min_length=1, max_length=2000)
    duration: float = Field(ge=0.1, le=600, json_schema_extra={"ui": {"important": True}})


class Mirelo20SoundEffect(_MireloSoundEffect):
    endpoint = "sound_effect"
    model_name = "mirelo_sfx_2_0"


class Mirelo21SoundEffect(_MireloSoundEffect):
    endpoint = "sound_effect"
    model_name = "mirelo_sfx_2_1"


class ElevenTextToSound(RunwayModel):
    endpoint = "sound_effect"
    model_name = "eleven_text_to_sound_v2"
    model_config = ConfigDict(extra="allow")

    promptText: PrimaryText = Field(min_length=1, max_length=3000)
    duration: float = Field(default_factory=lambda: None, ge=0.5, le=30)
    loop: bool = False


class _MireloVideoToAudio(_Mirelo):
    videoUri: VideoURI = Field(json_schema_extra={"ui": {"important": True}})
    duration: float = Field(ge=1, le=600, json_schema_extra={"ui": {"important": True}})
    promptText: PrimaryText = Field(default_factory=lambda: None, min_length=1, max_length=2000)
    preserveSpeech: bool = Field(default_factory=lambda: None)


class Mirelo20VideoToAudio(_MireloVideoToAudio):
    endpoint = "video_to_audio"
    model_name = "mirelo_sfx_2_0"


class Mirelo21VideoToAudio(_MireloVideoToAudio):
    endpoint = "video_to_audio"
    model_name = "mirelo_sfx_2_1"


class _GlossaryEntry(Model):
    model_config = ConfigDict(strict=True, extra="allow")

    source: str = Field(min_length=1)
    target: str = Field(min_length=1)


class SeedVideoToAudio(_SeedAudioOutput):
    endpoint = "video_to_audio"
    model_name = "seed_audio_1_5"

    videoUri: VideoURI = Field(json_schema_extra={"ui": {"important": True}})
    targetLanguage: Literal[
        "zh",
        "en",
        "ja",
        "ko",
        "de",
        "fr",
        "pt-BR",
        "th",
        "id",
        "vi",
        "ms",
        "fil",
        "it",
        "ru",
        "nl",
        "pl",
        "tr",
        "sv",
        "es-ES",
        "es-MX",
        "ar",
        "pt-PT",
        "fi",
        "da",
        "no",
        "cs",
        "hu",
        "el",
        "ro",
        "hi",
    ] = Field(json_schema_extra={"ui": {"important": True}})
    glossaries: list[_GlossaryEntry] = Field(default=[])


class _SpeechAudio(Model):
    model_config = ConfigDict(strict=True, extra="allow")

    type: Literal["audio"]
    uri: AudioURI


class _SpeechVideo(Model):
    model_config = ConfigDict(strict=True, extra="allow")

    type: Literal["video"]
    uri: VideoURI


class ElevenSpeechToSpeech(RunwayModel):
    # The result has the type of the media sent: a video comes back as a re-voiced video.
    output_modalities = ("audio", "video")
    endpoint = "speech_to_speech"
    model_name = "eleven_multilingual_sts_v2"
    model_config = ConfigDict(extra="allow")

    removeBackgroundNoise: bool = Field(default_factory=lambda: None)
    media: _SpeechAudio | _SpeechVideo = Field(
        discriminator="type", json_schema_extra={"ui": {"important": True}}
    )
    voice: RunwayPresetVoice = Field(
        discriminator="type", json_schema_extra={"ui": {"important": True}}
    )


class SeedTextToSpeech(_SeedAudioControls):
    endpoint = "text_to_speech"
    model_name = "seed_audio"

    promptText: SeedAudioPrompt
    voice: _SeedAudioVoiceAllowingExtraFields = Field(
        default_factory=lambda: None, json_schema_extra={"ui": {"important": True}}
    )


class Seed15TextToSpeech(_SeedAudioOutput):
    endpoint = "text_to_speech"
    model_name = "seed_audio_1_5"

    speechRate: RateAdjustment = 0
    loudnessRate: RateAdjustment = 0
    pitchRate: PitchAdjustment = 0
    promptText: PrimaryText = Field(min_length=1)
    voice: _SeedAudioVoice = Field(
        default_factory=lambda: None, json_schema_extra={"ui": {"important": True}}
    )
    referenceAudios: list[AudioURI] = Field(
        default_factory=lambda: None, min_length=0, max_length=6
    )
    referenceImages: list[ImageURI] = Field(
        default_factory=lambda: None, min_length=0, max_length=1
    )
    videoUri: VideoURI = Field(default_factory=lambda: None)


class _ElevenV4(RunwayModel):
    model_config = ConfigDict(extra="allow")
    seed_field = "seed"

    promptText: PrimaryText = Field(min_length=1)
    voice: SpeechVoice
    stability: UnitNumber = Field(default_factory=lambda: None)
    similarityBoost: UnitNumber = Field(default_factory=lambda: None)
    style: UnitNumber = Field(default_factory=lambda: None)
    speed: float = Field(default_factory=lambda: None, ge=0.7, le=1.2)
    useSpeakerBoost: bool = Field(default_factory=lambda: None)
    languageCode: LanguageCode = Field(default_factory=lambda: None)
    previousText: Textarea = Field(default_factory=lambda: None)
    nextText: Textarea = Field(default_factory=lambda: None)
    seed: Seed = Field(default_factory=lambda: None)


class ElevenV4(_ElevenV4):
    endpoint = "text_to_speech"
    model_name = "eleven_v4"


class ElevenV4Turbo(_ElevenV4):
    endpoint = "text_to_speech"
    model_name = "eleven_v4_turbo"


class ElevenMultilingualV2(RunwayModel):
    endpoint = "text_to_speech"
    model_name = "eleven_multilingual_v2"
    model_config = ConfigDict(extra="allow")

    promptText: VisualPrompt = Field(
        json_schema_extra={"ui": {"important": True, "field": "textarea"}}
    )
    voice: SpeechVoice


class _GeminiTurn(Model):
    model_config = ConfigDict(strict=True, extra="allow")

    text: Textarea = Field(min_length=1)
    style: Textarea = Field(default_factory=lambda: None, min_length=1, max_length=200)
    speaker: int = Field(default_factory=lambda: None, ge=0, le=1)


class _GeminiTextToSpeech(RunwayModel):
    voiceIds: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(
        min_length=1, max_length=2, json_schema_extra={"ui": {"important": True}}
    )
    turns: list[_GeminiTurn] = Field(
        min_length=1, max_length=100, json_schema_extra={"ui": {"important": True}}
    )
    languageCode: LanguageCode = Field(default_factory=lambda: None)

    @model_validator(mode="after")
    def _verify_speakers(self):
        previous = None
        for index, turn in enumerate(self.turns):
            speaker = turn.speaker if turn.speaker is not None else 0
            location = ("turns", index, "speaker")
            if speaker >= len(self.voiceIds):
                raise FieldRuleError(
                    "{0} has no matching voice in {1}. Set {0} to a position in {1}.",
                    location,
                    "voiceIds",
                )
            if len(self.voiceIds) > 1 and speaker == previous:
                raise FieldRuleError(
                    "{0} and {1} use the same voice. Set {1} to the other voice.",
                    ("turns", index - 1, "speaker"),
                    location,
                )
            previous = speaker
        if len(self.voiceIds) == 1 and len(self.turns) > 1:
            raise FieldRuleError(
                "{0} has multiple turns for a single voice. Use one turn or supply two "
                "voices in {1} and alternate speakers.",
                "turns",
                "voiceIds",
            )
        return self


class GeminiFlashTTS(_GeminiTextToSpeech):
    endpoint = "text_to_speech"
    model_name = "gemini_3.8_flash_tts"


class GeminiFlashLiteTTS(_GeminiTextToSpeech):
    endpoint = "text_to_speech"
    model_name = "gemini_3.8_flash_lite_tts"


class _FishDramaVoice(Model):
    model_config = ConfigDict(strict=True)

    type: Literal["preset"]
    presetId: FishVoiceName


class FishDrama3(RunwayModel):
    endpoint = "text_to_speech"
    model_name = "fish_drama_3"

    promptText: FishAudioPrompt
    voice: _FishDramaVoice = Field(default_factory=lambda: None)
    outputFormat: Literal["mp3", "wav"] = "mp3"


class _FishPresetVoice(Model):
    model_config = ConfigDict(strict=True)

    type: Literal["fish-preset"]
    presetId: FishVoiceName


class FishS21Pro(RunwayModel):
    endpoint = "text_to_speech"
    model_name = "fish_s2_1_pro"

    promptText: FishAudioPrompt
    voice: _FishPresetVoice = Field(default_factory=lambda: None, discriminator="type")
    format: Literal["mp3", "wav"] = "mp3"


class _MusicChunk(Model):
    model_config = ConfigDict(strict=True)

    text: Textarea = Field(
        max_length=6132, description="Use at most 30 lines of 200 characters each."
    )
    durationMs: int = Field(ge=3000, le=120000)
    positiveStyles: list[str] = Field(max_length=50)
    negativeStyles: list[str] = Field(default_factory=lambda: None, max_length=50)
    contextAdherence: Literal["low", "medium", "high"] = Field(default_factory=lambda: None)

    @model_validator(mode="after")
    def _lyric_lines(self):
        lines = self.text.splitlines()
        if len(lines) > 30 or any(len(line) > 200 for line in lines):
            raise FieldRuleError(
                "{0} exceeds the line limits. Use at most 30 lines of 200 characters each.",
                "text",
            )
        return self


class _CompositionPlan(Model):
    model_config = ConfigDict(strict=True)

    chunks: list[_MusicChunk] = Field(
        min_length=1, max_length=30, description="Use a total duration of 3000 to 600000 ms."
    )

    @model_validator(mode="after")
    def _total_duration(self):
        if not 3000 <= sum(chunk.durationMs for chunk in self.chunks) <= 600000:
            raise FieldRuleError(
                "{0} has an unsupported total duration. Adjust durationMs in {0} to total "
                "between 3000 and 600000 milliseconds.",
                "chunks",
            )
        return self


class ElevenMusicV25(RunwayModel):
    endpoint = "text_to_music"
    model_name = "eleven_music_v2_5"
    _source_fields: ClassVar = ("promptText", "compositionPlan")
    _input_choices = (("exactly_one_of", _source_fields),)

    promptText: PrimaryText = Field(
        default_factory=lambda: None,
        min_length=1,
        max_length=4100,
        description="Describe the intended music. Use promptText or compositionPlan.",
    )
    duration: int = Field(
        default_factory=lambda: None,
        ge=3,
        le=600,
        description="Duration in seconds for promptText. Runway defaults to 30 seconds.",
    )
    instrumental: bool = Field(default_factory=lambda: None)
    compositionPlan: _CompositionPlan = Field(
        default_factory=lambda: None,
        description="Use without promptText, duration, or instrumental.",
        json_schema_extra={"ui": {"important": True}},
    )

    @model_validator(mode="after")
    def _input_mode(self):
        if self.compositionPlan is not None:
            conflicts = [
                field
                for field in ("promptText", "duration", "instrumental")
                if getattr(self, field) is not None
            ]
            if conflicts:
                raise FieldRuleError(
                    "{0} cannot be combined with {conflicts}. "
                    "To use {0}, leave {conflicts} empty. "
                    "For prompt-based generation, leave {0} empty and provide promptText.",
                    "compositionPlan",
                    *conflicts,
                    conflicts=" and ".join(conflicts),
                )
        elif self.promptText is None:
            raise FieldRuleError.exactly_one_of(*self._source_fields)
        return self


class AceMusicV1(RunwayModel):
    endpoint = "text_to_music"
    model_name = "ace_music_v1"

    promptText: PrimaryText = Field(min_length=1, max_length=2000)
    lyrics: Textarea = Field(default_factory=lambda: None, min_length=1, max_length=5000)
    instrumental: bool = Field(default_factory=lambda: None)
    duration: int = Field(default_factory=lambda: None, ge=30, le=360)
    format: Literal["mp3", "wav", "flac"] = "mp3"

    @model_validator(mode="after")
    def _instrumental_has_no_lyrics(self):
        if self.instrumental and self.lyrics is not None:
            raise FieldRuleError(
                "{0} cannot be used when {1} is true. Leave {0} empty or set {1} to false.",
                "lyrics",
                "instrumental",
            )
        return self


class ElevenVoiceDubbing(RunwayModel):
    endpoint = "voice_dubbing"
    model_name = "eleven_voice_dubbing"
    model_config = ConfigDict(extra="allow")

    audioUri: AudioURI = Field(json_schema_extra={"ui": {"important": True}})
    targetLang: Literal[
        "en",
        "hi",
        "pt",
        "zh",
        "es",
        "fr",
        "de",
        "ja",
        "ar",
        "ru",
        "ko",
        "id",
        "it",
        "nl",
        "tr",
        "pl",
        "sv",
        "fil",
        "ms",
        "ro",
        "uk",
        "el",
        "cs",
        "da",
        "fi",
        "bg",
        "hr",
        "sk",
        "ta",
    ] = Field(json_schema_extra={"ui": {"important": True}})
    disableVoiceCloning: bool = Field(default_factory=lambda: None)
    dropBackgroundAudio: bool = Field(default_factory=lambda: None)
    numSpeakers: int = Field(default_factory=lambda: None, gt=0)


class ElevenVoiceIsolation(RunwayModel):
    endpoint = "voice_isolation"
    model_name = "eleven_voice_isolation"
    model_config = ConfigDict(extra="allow")

    audioUri: AudioURI = Field(json_schema_extra={"ui": {"important": True}})


class SeedAudioToAudio(_SeedAudioOutput):
    endpoint = "audio_to_audio"
    model_name = "seed_audio_1_5"

    audioUri: AudioURI = Field(json_schema_extra={"ui": {"important": True}})
    promptText: PrimaryText = Field(min_length=1)


AUDIO_MODELS = (
    SeedSoundEffect,
    Mirelo20SoundEffect,
    ElevenTextToSound,
    Mirelo21SoundEffect,
    Mirelo20VideoToAudio,
    SeedVideoToAudio,
    Mirelo21VideoToAudio,
    ElevenSpeechToSpeech,
    SeedTextToSpeech,
    ElevenV4,
    GeminiFlashTTS,
    GeminiFlashLiteTTS,
    ElevenMultilingualV2,
    ElevenV4Turbo,
    Seed15TextToSpeech,
    FishDrama3,
    FishS21Pro,
    ElevenMusicV25,
    AceMusicV1,
    ElevenVoiceDubbing,
    ElevenVoiceIsolation,
    SeedAudioToAudio,
)

import typing

import pydantic

type Dtype = typing.Literal["float32", "bfloat16", "float16"]


class StrictModel(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra="forbid")


class GroundingDinoSam2Configuration(StrictModel):
    type: typing.Literal["grounding-dino-sam2"]
    grounding_model: str = "IDEA-Research/grounding-dino-tiny"
    threshold: float = pydantic.Field(0.35, ge=0, le=1)
    segmentation_model: str = "facebook/sam2.1-hiera-tiny"
    deformable_attention_path: str = "kernels-community/deformable-detr"
    dtype: Dtype = "float32"
    keep_on_device: bool = True


class Sam3Configuration(StrictModel):
    type: typing.Literal["sam3"]
    model: str = "facebook/sam3"
    threshold: float = pydantic.Field(0.5, ge=0, le=1)
    mask_threshold: float = 0.5
    dtype: Dtype = "float32"
    keep_on_device: bool = True


class CraftConfiguration(StrictModel):
    type: typing.Literal["craft"]
    model_path: str = "craft_mlt_25k.zip"
    region_threshold: float = 0.4
    affinity_threshold: float = 0.4
    dtype: Dtype = "float32"
    keep_on_device: bool = True


class BigLamaConfiguration(StrictModel):
    type: typing.Literal["big-lama"]
    model_path: str = "big-lama.pt"
    keep_on_device: bool = True


class OsorConfiguration(StrictModel):
    type: typing.Literal["osor"]
    base_model: str = "diffusers/stable-diffusion-xl-1.0-inpainting-0.1"
    weights_path: str = (
        "QinmingZhou/OSOR/osor-sdxlinpainting/weights/sdxlinpainting_phase2.pth"
    )
    seed: int | None = None
    dtype: Dtype = "float32"
    keep_on_device: bool = True


class GptImageConfiguration(StrictModel):
    type: typing.Literal["gpt-image"]
    model: str = "gpt-image-2.5-sunburst"
    quality: str = "high"


class QwenImageEditComponentConfiguration(StrictModel):
    keep_on_device: bool = True


class QwenImageEditConfiguration(StrictModel):
    type: typing.Literal["qwen-image-edit"]
    model: str = "Qwen/Qwen-Image-Edit-2511"
    transformer_path: str = (
        "unsloth/Qwen-Image-Edit-2511-GGUF/qwen-image-edit-2511-Q4_K_M.gguf"
    )
    lightning_path: str = "lightx2v/Qwen-Image-Edit-2511-Lightning/Qwen-Image-Edit-2511-Lightning-8steps-V1.0-bf16.safetensors"
    remover_path: str = "prithivMLmods/QIE-2511-Object-Remover-v2/Qwen-Image-Edit-2511-Object-Remover-v2-9200.safetensors"
    steps: int = 8
    # ComfyUI leaves float16 out of Qwen-Image's supported_inference_dtypes: https://github.com/comfyanonymous/ComfyUI/blob/master/comfy/supported_models.py
    dtype: typing.Literal["float32", "bfloat16"] = "float32"
    text_encoder: QwenImageEditComponentConfiguration = pydantic.Field(
        default_factory=QwenImageEditComponentConfiguration
    )
    transformer: QwenImageEditComponentConfiguration = pydantic.Field(
        default_factory=QwenImageEditComponentConfiguration
    )
    vae: QwenImageEditComponentConfiguration = pydantic.Field(
        default_factory=QwenImageEditComponentConfiguration
    )


class LoraConfiguration(StrictModel):
    path: str
    weight: float = pydantic.Field(1.0, allow_inf_nan=False)


class SdxlInpaintingConfiguration(StrictModel):
    type: typing.Literal["sdxl-inpainting"]
    base_model: str = "diffusers/stable-diffusion-xl-1.0-inpainting-0.1"
    prompt: str = (
        "a photo of an empty room, plain wall, clean floor, sharp, high detail"
    )
    negative_prompt: str = "furniture, object, plant, blurry, smudge"
    guidance_scale: float = pydantic.Field(6.0, ge=0, allow_inf_nan=False)
    strength: float = pydantic.Field(0.4, gt=0, le=1)
    steps: int = pydantic.Field(30, gt=0)
    # Merged into base_model in order, each scaled by its weight
    loras: list[LoraConfiguration] = []
    # Overrides base_model's scheduler, as distilled LoRAs such as Hyper-SD and SDXL-Lightning are trained on trailing timesteps
    timestep_spacing: typing.Literal["leading", "linspace", "trailing"] | None = None
    seed: int | None = None
    dtype: Dtype = "float32"
    keep_on_device: bool = True

    @pydantic.model_validator(mode="after")
    def validate_denoising_steps(self) -> typing.Self:
        # https://github.com/huggingface/diffusers/blob/v0.41.0/src/diffusers/pipelines/stable_diffusion_xl/pipeline_stable_diffusion_xl_inpaint.py
        if int(self.steps * self.strength) < 1:
            raise ValueError(
                f"steps {self.steps} times strength {self.strength} must reach 1"
            )
        return self


class VitMatteConfiguration(StrictModel):
    type: typing.Literal["vitmatte"]
    model: str = "hustvl/vitmatte-base-distinctions-646"
    # Pixels on each side of the located edge left for the model to decide
    trimap_width: int = pydantic.Field(20, gt=0)
    dtype: Dtype = "float32"
    keep_on_device: bool = True


class MogeConfiguration(StrictModel):
    type: typing.Literal["moge"]
    model_path: str = "Ruicheng/moge-2-vitl-normal/model.pt"
    dtype: Dtype = "float32"
    keep_on_device: bool = True


class PctNetConfiguration(StrictModel):
    type: typing.Literal["pct-net"]
    model_path: str = "PCTNet_ViT.pth"
    dtype: Dtype = "float32"
    keep_on_device: bool = True


class IcLightConfiguration(StrictModel):
    type: typing.Literal["ic-light"]
    base_model: str = "stablediffusionapi/realistic-vision-v51"
    weights_path: str = "lllyasviel/ic-light/iclight_sd15_fbc.safetensors"
    # https://github.com/lllyasviel/IC-Light/blob/main/gradio_demo_bg.py
    steps: int = pydantic.Field(25, gt=0)
    guidance_scale: float = pydantic.Field(7.0, ge=0, allow_inf_nan=False)
    added_prompt: str = "best quality"
    negative_prompt: str = "lowres, bad anatomy, bad hands, cropped, worst quality"
    # The first result is redrawn this many times larger, which sharpens the light it draws, unless null
    highres_scale: float | None = pydantic.Field(1.5, gt=1, allow_inf_nan=False)
    highres_strength: float = pydantic.Field(0.5, gt=0, le=1)
    dtype: Dtype = "float32"
    keep_on_device: bool = True

    @pydantic.model_validator(mode="after")
    def validate_highres_strength(self) -> typing.Self:
        if "highres_strength" in self.model_fields_set and self.highres_scale is None:
            raise ValueError("highres_strength applies only with highres_scale")
        return self

    @pydantic.model_validator(mode="after")
    def validate_denoising_steps(self) -> typing.Self:
        # https://github.com/huggingface/diffusers/blob/v0.41.0/src/diffusers/pipelines/stable_diffusion/pipeline_stable_diffusion_img2img.py
        steps = round(self.steps / self.highres_strength)
        if self.highres_scale is not None and int(steps * self.highres_strength) < 1:
            raise ValueError(
                f"steps {self.steps} times highres_strength {self.highres_strength} must reach 1"
            )
        return self


class DecisionsConfiguration(StrictModel):
    name: str
    type: typing.Literal["decisions"]
    model: str = "gpt-6-luna"
    context: str
    reproduction_instructions: str
    exposure_instructions: str
    white_balance_instructions: str
    # {description} names the correction the second image went through
    prefer_instructions: str
    harm_instructions: str
    reproduction_threshold: float = pydantic.Field(0.5, ge=0, le=1)
    need_threshold: float = pydantic.Field(0.5, ge=0, le=1)
    prefer_threshold: float = pydantic.Field(0.5, ge=0, le=1)
    harm_threshold: float = pydantic.Field(0.5, ge=0, le=1)
    # Taken by /v1/enhance unless the request gives strength
    strength: float = pydantic.Field(0.5, ge=0, le=1)


class ClefConfiguration(StrictModel):
    name: str
    type: typing.Literal["clef"]
    model: str = "Cloudflare/clef-flash"
    context: str
    reproduction_instructions: str
    exposure_instructions: str
    white_balance_instructions: str
    # {description} names the correction the second image went through
    prefer_instructions: str
    harm_instructions: str
    reproduction_threshold: float = pydantic.Field(0.5, ge=0, le=1)
    need_threshold: float = pydantic.Field(0.5, ge=0, le=1)
    prefer_threshold: float = pydantic.Field(0.5, ge=0, le=1)
    harm_threshold: float = pydantic.Field(0.5, ge=0, le=1)
    # Taken by /v1/enhance unless the request gives strength
    strength: float = pydantic.Field(0.5, ge=0, le=1)
    dtype: Dtype = "bfloat16"
    keep_on_device: bool = True


class SwinirConfiguration(StrictModel):
    name: str
    type: typing.Literal["swinir"]
    model_path: str = "003_realSR_BSRGAN_DFOWMFC_s64w8_SwinIR-L_x4_GAN.pth"
    keep_on_device: bool = True


class RealEsrganConfiguration(StrictModel):
    name: str
    type: typing.Literal["real-esrgan"]
    model_path: str = "realesr-general-x4v3.pth"
    weak_denoise_model_path: str = "realesr-general-wdn-x4v3.pth"
    # Weighs model_path against weak_denoise_model_path, as Real-ESRGAN's -dn does, since model_path alone paints fine textures such as rugs flat
    denoise_strength: float = pydantic.Field(0.2, ge=0, le=1)
    dtype: Dtype = "float32"
    keep_on_device: bool = True


type ObjectLocatorConfiguration = typing.Annotated[
    GroundingDinoSam2Configuration | Sam3Configuration,
    pydantic.Field(discriminator="type"),
]


type InpainterConfiguration = typing.Annotated[
    BigLamaConfiguration
    | OsorConfiguration
    | GptImageConfiguration
    | QwenImageEditConfiguration,
    pydantic.Field(discriminator="type"),
]


type HarmonizerConfiguration = typing.Annotated[
    PctNetConfiguration | IcLightConfiguration,
    pydantic.Field(discriminator="type"),
]


type UpscalerConfiguration = typing.Annotated[
    SwinirConfiguration | RealEsrganConfiguration,
    pydantic.Field(discriminator="type"),
]


type EnhancerConfiguration = typing.Annotated[
    DecisionsConfiguration | ClefConfiguration,
    pydantic.Field(discriminator="type"),
]


class RemoveConfiguration(StrictModel):
    # Removes the prompt's objects overlapping none nearer, locating objects again after each round
    redetect: bool = False
    # Bounds redetect when it keeps finding remnants of removed objects
    max_removals: int = pydantic.Field(12, gt=0)
    # The second refinement follows removing what redetect locates after the first
    max_refinements: int = pydantic.Field(1, ge=1, le=2)
    remove_additions: bool = False
    whole_image: bool = False

    @pydantic.model_validator(mode="after")
    def validate_max_removals(self) -> typing.Self:
        if "max_removals" in self.model_fields_set and not self.redetect:
            raise ValueError("max_removals applies only with redetect")
        return self


class ReplaceConfiguration(StrictModel):
    whole_image: bool = False


class InsertConfiguration(StrictModel):
    whole_image: bool = False


class SurfaceConfiguration(StrictModel):
    # Taken up to its edges, the floor of an entrance had 0.58 of its points on the plane fitted in place of 0.99
    erosion: int = pydantic.Field(15, ge=0)
    inlier_meters: float = pydantic.Field(0.02, gt=0, allow_inf_nan=False)
    iterations: int = pydantic.Field(500, gt=0)
    samples: int = pydantic.Field(20000, ge=3)


class Pipeline(StrictModel):
    name: str
    object_locator: ObjectLocatorConfiguration
    text_locator: CraftConfiguration
    inpainter: InpainterConfiguration
    refiner: SdxlInpaintingConfiguration | None = None
    matting: VitMatteConfiguration | None = None
    geometry: MogeConfiguration | None = None
    # Applied in order to what /v1/background keeps
    harmonizers: list[HarmonizerConfiguration] = []
    # Names the upscaler in upscalers that enlarges what the inpainter or the refiner draws meegeren.inpainter.UPSCALER_MIN_RATIO times smaller than the area it fills or more
    upscaler: str | None = None
    remove: RemoveConfiguration = pydantic.Field(default_factory=RemoveConfiguration)
    replace: ReplaceConfiguration = pydantic.Field(default_factory=ReplaceConfiguration)
    insert: InsertConfiguration = pydantic.Field(default_factory=InsertConfiguration)
    surface: SurfaceConfiguration = pydantic.Field(default_factory=SurfaceConfiguration)

    @pydantic.model_validator(mode="after")
    def validate_max_refinements(self) -> typing.Self:
        if "max_refinements" in self.remove.model_fields_set and (
            not self.remove.redetect or self.refiner is None
        ):
            raise ValueError("max_refinements applies only with redetect and refiner")
        return self

    @pydantic.model_validator(mode="after")
    def validate_remove_additions(self) -> typing.Self:
        if "remove_additions" in self.remove.model_fields_set and self.refiner is None:
            raise ValueError("remove_additions applies only with refiner")
        return self

    @pydantic.model_validator(mode="after")
    def validate_surface(self) -> typing.Self:
        if self.surface.model_fields_set and self.geometry is None:
            raise ValueError("surface applies only with geometry")
        return self

    @pydantic.model_validator(mode="after")
    def validate_whole_image(self) -> typing.Self:
        if any(
            "whole_image" in c.model_fields_set
            for c in (self.remove, self.replace, self.insert)
        ) and not isinstance(
            self.inpainter, GptImageConfiguration | QwenImageEditConfiguration
        ):
            raise ValueError(
                "whole_image applies only with gpt-image or qwen-image-edit"
            )
        return self


class Placement(StrictModel):
    position_x: float
    position_y: float
    width_meters: float
    depth_meters: float
    height_meters: float
    rotation_degrees: float


class Surface(StrictModel):
    width: int = pydantic.Field(
        description="The width of `image` once its EXIF orientation is applied"
    )
    height: int = pydantic.Field(
        description="The height of `image` once its EXIF orientation is applied"
    )
    intrinsics: list[list[float]] = pydantic.Field(
        description="The 3x3 camera matrix in pixels, with the top-left corner of `image` at (0, 0)"
    )
    normal: list[float] = pydantic.Field(
        description="The unit normal of the plane, facing the camera, with which every point `X` on the plane satisfies `normal · X + distance = 0` in camera coordinates with x right, y down and z forward, in meters"
    )
    distance: float = pydantic.Field(
        description="The distance from the camera to the plane in meters, such as the camera's height above a floor"
    )
    inliers: float = pydantic.Field(
        description="The fraction of the points fitted within `inlier_meters` of the plane"
    )


class LocatedObject(StrictModel):
    label: str = pydantic.Field(
        description="The phrase of `prompt` naming the object, or `text` for a connected region of text"
    )
    x: int = pydantic.Field(
        description="The left of the bounding box in pixels of `image` once its EXIF orientation is applied"
    )
    y: int = pydantic.Field(
        description="The top of the bounding box in pixels of `image` once its EXIF orientation is applied"
    )
    width: int = pydantic.Field(description="The width of the bounding box in pixels")
    height: int = pydantic.Field(description="The height of the bounding box in pixels")


class Objects(StrictModel):
    width: int = pydantic.Field(
        description="The width of `image` once its EXIF orientation is applied"
    )
    height: int = pydantic.Field(
        description="The height of `image` once its EXIF orientation is applied"
    )
    objects: list[LocatedObject]


class Configuration(StrictModel):
    pipelines: list[Pipeline] = []
    upscalers: list[UpscalerConfiguration] = []
    enhancers: list[EnhancerConfiguration] = []

    @pydantic.model_validator(mode="after")
    def validate_not_empty(self) -> typing.Self:
        if (
            len(self.pipelines) == 0
            and len(self.upscalers) == 0
            and len(self.enhancers) == 0
        ):
            raise ValueError("pipelines, upscalers or enhancers must not be empty")
        return self

    @pydantic.model_validator(mode="after")
    def validate_unique_names(self) -> typing.Self:
        # e2e.sh writes what each pipeline, upscaler and enhancer returns to a directory named after it
        names = (
            [pipeline.name for pipeline in self.pipelines]
            + [upscaler.name for upscaler in self.upscalers]
            + [enhancer.name for enhancer in self.enhancers]
        )
        duplicates = sorted({name for name in names if names.count(name) > 1})
        if len(duplicates) > 0:
            raise ValueError(
                f"pipeline, upscaler and enhancer names must be unique: {duplicates}"
            )
        return self

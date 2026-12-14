# MoGe-2's point map model, laid out to load the weights published with https://github.com/microsoft/MoGe (MIT), whose encoder is DINOv2 (Apache-2.0)
import numpy
import PIL.Image
import torch
import torch.nn
import torch.nn.functional

import meegeren.geometry
import meegeren.offload
import meegeren.telemetry

DINOV2_PATCH_SIZE = 14
DINOV2_HEAD_DIMENSION = 64
# https://github.com/facebookresearch/dinov2/issues/8
DINOV2_INTERPOLATE_OFFSET = 0.1
# https://github.com/microsoft/MoGe/blob/74fbce054ebed49800de42d0ad0e83495065719a/moge/utils/geometry_torch.py solves the focal length and the depth shift on points downsampled to this size
FOCAL_SHIFT_SIZE = (64, 64)


class Attention(torch.nn.Module):
    def __init__(self, dimension: int, heads: int):
        super().__init__()
        self.heads = heads
        self.qkv = torch.nn.Linear(dimension, dimension * 3)
        self.proj = torch.nn.Linear(dimension, dimension)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        batch, tokens, dimension = x.shape
        q, k, v = (
            self.qkv(x)
            .reshape(batch, tokens, 3, self.heads, dimension // self.heads)
            .permute(2, 0, 3, 1, 4)
        )
        return self.proj(
            torch.nn.functional.scaled_dot_product_attention(q, k, v)
            .transpose(1, 2)
            .reshape(batch, tokens, dimension)
        )


class LayerScale(torch.nn.Module):
    def __init__(self, dimension: int):
        super().__init__()
        self.gamma = torch.nn.Parameter(torch.ones(dimension))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return x * self.gamma


class Mlp(torch.nn.Module):
    def __init__(self, dimension: int):
        super().__init__()
        self.fc1 = torch.nn.Linear(dimension, dimension * 4)
        self.fc2 = torch.nn.Linear(dimension * 4, dimension)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.fc2(torch.nn.functional.gelu(self.fc1(x)))


class Block(torch.nn.Module):
    def __init__(self, dimension: int, heads: int):
        super().__init__()
        self.norm1 = torch.nn.LayerNorm(dimension, eps=1e-6)
        self.attn = Attention(dimension, heads)
        self.ls1 = LayerScale(dimension)
        self.norm2 = torch.nn.LayerNorm(dimension, eps=1e-6)
        self.mlp = Mlp(dimension)
        self.ls2 = LayerScale(dimension)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = x + self.ls1(self.attn(self.norm1(x)))
        return x + self.ls2(self.mlp(self.norm2(x)))


class PatchEmbed(torch.nn.Module):
    def __init__(self, dimension: int):
        super().__init__()
        self.proj = torch.nn.Conv2d(
            3, dimension, kernel_size=DINOV2_PATCH_SIZE, stride=DINOV2_PATCH_SIZE
        )


class VisionTransformer(torch.nn.Module):
    def __init__(self, dimension: int, depth: int, positions: int):
        super().__init__()
        self.cls_token = torch.nn.Parameter(torch.zeros(1, 1, dimension))
        self.pos_embed = torch.nn.Parameter(torch.zeros(1, positions + 1, dimension))
        # Loaded with the published weights, but only used in training
        self.mask_token = torch.nn.Parameter(torch.zeros(1, dimension))
        self.patch_embed = PatchEmbed(dimension)
        self.blocks = torch.nn.ModuleList(
            [Block(dimension, dimension // DINOV2_HEAD_DIMENSION) for _ in range(depth)]
        )
        self.norm = torch.nn.LayerNorm(dimension, eps=1e-6)

    def forward(
        self, x: torch.Tensor, rows: int, columns: int, layers: list[int]
    ) -> list[torch.Tensor]:
        tokens = self.patch_embed.proj(x).flatten(2).transpose(1, 2)
        tokens = torch.cat((self.cls_token.expand(x.shape[0], -1, -1), tokens), dim=1)
        side = round((self.pos_embed.shape[1] - 1) ** 0.5)
        positions = torch.nn.functional.interpolate(
            self.pos_embed[:, 1:]
            .float()
            .reshape(1, side, side, -1)
            .permute(0, 3, 1, 2),
            scale_factor=(
                (rows + DINOV2_INTERPOLATE_OFFSET) / side,
                (columns + DINOV2_INTERPOLATE_OFFSET) / side,
            ),
            mode="bicubic",
        )
        tokens = tokens + torch.cat(
            (self.pos_embed[:, :1].float(), positions.flatten(2).transpose(1, 2)),
            dim=1,
        ).to(tokens.dtype)
        outputs = []
        for i, block in enumerate(self.blocks):
            tokens = block(tokens)
            if i in layers:
                outputs.append(self.norm(tokens))
        return outputs


class Encoder(torch.nn.Module):
    def __init__(
        self,
        dimension: int,
        depth: int,
        positions: int,
        intermediate_layers: list[int],
        dim_out: int,
    ):
        super().__init__()
        self.intermediate_layers = intermediate_layers
        self.backbone = VisionTransformer(dimension, depth, positions)
        self.output_projections = torch.nn.ModuleList(
            [
                torch.nn.Conv2d(dimension, dim_out, kernel_size=1)
                for _ in intermediate_layers
            ]
        )
        self.register_buffer("image_mean", torch.zeros(1, 3, 1, 1))
        self.register_buffer("image_std", torch.ones(1, 3, 1, 1))

    def forward(
        self, image: torch.Tensor, rows: int, columns: int
    ) -> tuple[torch.Tensor, torch.Tensor]:
        x = torch.nn.functional.interpolate(
            image,
            (rows * DINOV2_PATCH_SIZE, columns * DINOV2_PATCH_SIZE),
            mode="bilinear",
            antialias=True,
        )
        outputs = self.backbone(
            (x - self.image_mean) / self.image_std,
            rows,
            columns,
            self.intermediate_layers,
        )
        features = sum(
            projection(output[:, 1:].transpose(1, 2).unflatten(2, (rows, columns)))
            for projection, output in zip(self.output_projections, outputs)
        )
        return features, outputs[-1][:, 0]


class ResidualConvBlock(torch.nn.Module):
    def __init__(self, channels: int):
        super().__init__()
        # The published weights take no normalization, which leaves identities at 0 and 3
        self.layers = torch.nn.Sequential(
            torch.nn.Identity(),
            torch.nn.ReLU(),
            torch.nn.Conv2d(channels, channels, 3, padding=1, padding_mode="replicate"),
            torch.nn.Identity(),
            torch.nn.ReLU(),
            torch.nn.Conv2d(channels, channels, 3, padding=1, padding_mode="replicate"),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return x + self.layers(x)


class ConvStack(torch.nn.Module):
    def __init__(
        self,
        dim_in: list[int | None],
        dim_res_blocks: list[int],
        dim_out: list[int | None] | None,
        resamplers: list[str],
        num_res_blocks: list[int],
        **_,
    ):
        super().__init__()
        self.input_blocks = torch.nn.ModuleList(
            [
                torch.nn.Identity() if i is None else torch.nn.Conv2d(i, d, 1)
                for i, d in zip(dim_in, dim_res_blocks)
            ]
        )
        self.resamplers = torch.nn.ModuleList(
            [
                torch.nn.Sequential(
                    torch.nn.ConvTranspose2d(i, o, kernel_size=2, stride=2),
                    torch.nn.Conv2d(o, o, 3, padding=1, padding_mode="replicate"),
                )
                if resampler == "conv_transpose"
                else torch.nn.Sequential(
                    torch.nn.Upsample(scale_factor=2, mode="bilinear"),
                    torch.nn.Conv2d(i, o, 3, padding=1, padding_mode="replicate"),
                )
                for i, o, resampler in zip(
                    dim_res_blocks[:-1], dim_res_blocks[1:], resamplers
                )
            ]
        )
        self.res_blocks = torch.nn.ModuleList(
            [
                torch.nn.Sequential(*(ResidualConvBlock(d) for _ in range(n)))
                for d, n in zip(dim_res_blocks, num_res_blocks)
            ]
        )
        self.output_blocks = torch.nn.ModuleList(
            [
                torch.nn.Identity() if o is None else torch.nn.Conv2d(d, o, 1)
                for o, d in zip(dim_out or [None] * len(dim_res_blocks), dim_res_blocks)
            ]
        )

    def forward(self, features: list[torch.Tensor]) -> list[torch.Tensor]:
        outputs = []
        x = 0
        for i in range(len(self.res_blocks)):
            x = self.res_blocks[i](x + self.input_blocks[i](features[i]))
            outputs.append(self.output_blocks[i](x))
            if i < len(self.res_blocks) - 1:
                x = self.resamplers[i](x)
        return outputs


def view_plane_uv(
    width: int, height: int, aspect_ratio: float, device: torch.device
) -> torch.Tensor:
    span_x = aspect_ratio / (1 + aspect_ratio**2) ** 0.5
    span_y = 1 / (1 + aspect_ratio**2) ** 0.5
    u = torch.linspace(
        -span_x * (width - 1) / width,
        span_x * (width - 1) / width,
        width,
        device=device,
    )
    v = torch.linspace(
        -span_y * (height - 1) / height,
        span_y * (height - 1) / height,
        height,
        device=device,
    )
    return torch.stack(torch.meshgrid(u, v, indexing="xy"), dim=-1)


class MogeModel(torch.nn.Module):
    def __init__(self, configuration: dict, state: dict[str, torch.Tensor]):
        super().__init__()
        self.encoder = Encoder(
            dimension=state["encoder.backbone.pos_embed"].shape[-1],
            depth=len(
                {
                    k.split(".")[3]
                    for k in state
                    if k.startswith("encoder.backbone.blocks.")
                }
            ),
            positions=state["encoder.backbone.pos_embed"].shape[1] - 1,
            intermediate_layers=configuration["encoder"]["intermediate_layers"],
            dim_out=configuration["encoder"]["dim_out"],
        )
        self.neck = ConvStack(**configuration["neck"])
        self.points_head = ConvStack(**configuration["points_head"])
        self.mask_head = ConvStack(**configuration["mask_head"])
        self.scale_head = torch.nn.Sequential(
            *(
                layer
                for i, o in zip(
                    configuration["scale_head"]["dims"][:-1],
                    configuration["scale_head"]["dims"][1:],
                )
                for layer in (torch.nn.Linear(i, o), torch.nn.ReLU())
            )
        )[:-1]
        self.num_tokens = configuration["num_tokens_range"][-1]

    def forward(
        self, image: torch.Tensor
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        _, _, height, width = image.shape
        aspect_ratio = width / height
        rows = round((self.num_tokens / aspect_ratio) ** 0.5)
        columns = round((self.num_tokens * aspect_ratio) ** 0.5)
        features, class_token = self.encoder(image, rows, columns)
        levels = []
        for level in range(5):
            uv = (
                view_plane_uv(
                    columns * 2**level, rows * 2**level, aspect_ratio, image.device
                )
                .permute(2, 0, 1)[None]
                .to(image.dtype)
            )
            levels.append(torch.cat((features, uv), dim=1) if level == 0 else uv)
        features = self.neck(levels)
        points, mask = (
            torch.nn.functional.interpolate(
                head(features)[-1].float(), (height, width), mode="bilinear"
            )
            for head in (self.points_head, self.mask_head)
        )
        points = points.permute(0, 2, 3, 1)
        # The published weights predict x and y over z and the log of z
        z = points[..., 2:].exp()
        points = torch.cat((points[..., :2] * z, z), dim=-1)
        return (
            points[0],
            mask[0, 0].sigmoid() > 0.5,
            self.scale_head(class_token).float().exp()[0, 0],
        )


class MogeGeometry(meegeren.geometry.Geometry):
    def __init__(
        self, model: MogeModel, dtype: torch.dtype, keep_on_device: bool, device: str
    ):
        self.model = model.to(device if keep_on_device else "cpu", dtype).eval()
        self.dtype = dtype
        self.keep_on_device = keep_on_device
        self.device = device

    @classmethod
    def from_file(
        cls, path: str, dtype: torch.dtype, keep_on_device: bool, device: str
    ) -> MogeGeometry:
        checkpoint = torch.load(path, map_location="cpu", weights_only=True)
        # Only points are estimated, so the normal head the published weights may carry is left out
        state = {
            k: v
            for k, v in checkpoint["model"].items()
            if not k.startswith("normal_head.")
        }
        model = MogeModel(checkpoint["model_config"], state)
        model.load_state_dict(state)
        return cls(
            model=model, dtype=dtype, keep_on_device=keep_on_device, device=device
        )

    @torch.inference_mode()
    def estimate(
        self, image: PIL.Image.Image
    ) -> tuple[numpy.ndarray, numpy.ndarray, numpy.ndarray]:
        with meegeren.telemetry.tracer.start_as_current_span("moge.estimate"):
            x = (
                torch.from_numpy(numpy.array(image))
                .to(self.device)
                .permute(2, 0, 1)[None]
                .to(self.dtype)
                / 255
            )
            with meegeren.offload.placed(self.device, self.keep_on_device, self.model):
                points, valid, scale = self.model(x)
            height, width = valid.shape
            aspect_ratio = width / height
            uv = view_plane_uv(width, height, aspect_ratio, points.device)
            # https://github.com/microsoft/MoGe/blob/74fbce054ebed49800de42d0ad0e83495065719a/moge/utils/geometry_torch.py takes the nearest of the points it solves on
            sampled = [
                torch.nn.functional.interpolate(
                    v.permute(2, 0, 1)[None].float(), FOCAL_SHIFT_SIZE, mode="nearest"
                )[0]
                .permute(1, 2, 0)
                .cpu()
                .numpy()
                for v in (points, uv, valid[..., None])
            ]
            sampled_valid = sampled[2][..., 0] > 0
            xy = sampled[0][sampled_valid][:, :2].astype(numpy.float64)
            z = sampled[0][sampled_valid][:, 2].astype(numpy.float64)
            target = sampled[1][sampled_valid].astype(numpy.float64)

            def solve(shift: float) -> tuple[numpy.ndarray, float]:
                projected = xy / (z + shift)[:, None]
                focal = (projected * target).sum() / numpy.square(projected).sum()
                return (focal * projected - target).ravel(), focal

            shift = 0.0
            residual, focal = solve(shift)
            for _ in range(100):
                difference = 1e-6 * max(1.0, abs(shift))
                jacobian = (solve(shift + difference)[0] - residual) / difference
                step = (jacobian @ residual) / (jacobian @ jacobian)
                # A full step can carry a point behind the camera, past which the cost rises
                for _ in range(50):
                    candidate, candidate_focal = solve(shift - step)
                    if candidate @ candidate < residual @ residual:
                        break
                    step /= 2
                else:
                    break
                previous = residual @ residual
                shift -= step
                residual, focal = candidate, candidate_focal
                if previous - residual @ residual <= 1e-3 * previous:
                    break
            depth = (points[..., 2] + shift) * scale
            valid = valid & (depth > 0)
            diagonal = (1 + aspect_ratio**2) ** 0.5
            focal_x = focal / 2 * diagonal / aspect_ratio * width
            focal_y = focal / 2 * diagonal * height
            columns = (torch.arange(width, device=depth.device) + 0.5)[None, :]
            rows = (torch.arange(height, device=depth.device) + 0.5)[:, None]
            unprojected = torch.stack(
                (
                    (columns - width / 2) / focal_x * depth,
                    (rows - height / 2) / focal_y * depth,
                    depth,
                ),
                dim=-1,
            )
            return (
                unprojected.cpu().numpy(),
                valid.cpu().numpy(),
                numpy.array(
                    [[focal_x, 0, width / 2], [0, focal_y, height / 2], [0, 0, 1]]
                ),
            )

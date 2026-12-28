# meegeren

<!-- TOC -->
* [meegeren](#meegeren)
  * [Features](#features)
  * [Usage](#usage)
    * [Pipelines](#pipelines)
    * [Precision comparison](#precision-comparison)
    * [Inpainter comparison](#inpainter-comparison)
    * [Object locator comparison](#object-locator-comparison)
    * [Text locator comparison](#text-locator-comparison)
    * [Refiner comparison](#refiner-comparison)
    * [Matting comparison](#matting-comparison)
    * [Harmonizer comparison](#harmonizer-comparison)
    * [Upscaler comparison](#upscaler-comparison)
    * [Enhancer comparison](#enhancer-comparison)
  * [Development](#development)
    * [E2E Testing](#e2e-testing)
    * [LoRA Training](#lora-training)
  * [Deployment](#deployment)
<!-- TOC -->

meegeren is a FastAPI server that removes, replaces and inserts objects named in natural language in images, replaces the background behind them, removes text, corrects exposure and white balance, and upscales images.

## Features

- [x] `POST /v1/remove` removes objects or text
- [x] `POST /v1/replace` redraws or restyles objects
- [x] `POST /v1/insert` draws new content beside or on objects
- [x] `POST /v1/background` replaces the background behind objects
- [x] `POST /v1/masks` returns the mask of objects
- [x] `POST /v1/objects` returns the labels and bounding boxes of objects
- [x] `POST /v1/surface` estimates the plane objects lie on
- [x] `POST /v1/upscale` upscales images
- [x] `POST /v1/enhance` corrects exposure and white balance

## Usage

`/docs` describes the fields of each endpoint.

```sh
$ curl -sSf -F image=@photo.jpg -F 'prompt=power line. person.' -o removed.png http://127.0.0.1:8080/v1/remove
$ curl -sSf -F image=@photo.jpg -F mask=@mask.png -o removed.png http://127.0.0.1:8080/v1/remove
$ curl -sSf -F image=@photo.jpg -F 'prompt=desk.' -F relation=on -F 'content=a potted plant' -o inserted.png http://127.0.0.1:8080/v1/insert
$ curl -sSf -F image=@photo.jpg -F 'prompt=sofa.' -F 'content=navy blue velvet' -F restyle=true -o restyled.png http://127.0.0.1:8080/v1/replace
$ curl -sSf -F image=@photo.jpg -F 'prompt=person. basket of snacks.' -F 'content=a quiet street in a European old town' -o background.png http://127.0.0.1:8080/v1/background
$ curl -sSf -F image=@photo.jpg -F 'prompt=sofa.' -F dilation=0 -o mask.png http://127.0.0.1:8080/v1/masks
$ curl -sSf -F image=@photo.jpg -F 'prompt=sofa. table.' -F text=true -o objects.json http://127.0.0.1:8080/v1/objects
$ curl -sSf -F image=@photo.jpg -F 'prompt=floor.' -o surface.json http://127.0.0.1:8080/v1/surface
$ curl -sSf -F image=@photo.jpg -F scale=2 -o upscaled.png http://127.0.0.1:8080/v1/upscale
$ curl -sSf -D - -F image=@photo.jpg -o enhanced.png http://127.0.0.1:8080/v1/enhance
```

| Endpoint | Requires |
|----------|----------|
| `/v1/replace`, `/v1/insert`, `/v1/background` | an inpainter of type `gpt-image` or `qwen-image-edit`, otherwise 501 |
| `/v1/surface`, `/v1/insert` with `relation=at` | a pipeline with `geometry`, otherwise 501 |

`/v1/objects` and `/v1/background` return 422 when nothing matches.

`iiify.sh` writes an IIIF Presentation 3 Manifest annotating the objects `/v1/objects` finds in an image.

```sh
$ ./iiify.sh --id https://example.org/iiif/photo --prompt 'sofa. table.' --text https://example.org/images/photo.jpg > manifest.json
```

### Pipelines

`CONFIG_FILE` lists `pipelines`, `upscalers` and `enhancers`, and `PIPELINE`, `UPSCALER` and `ENHANCER` name the one of each to load.
`make dev` sets the first two to `quality` and `real-esrgan` unless given, and endpoints needing one left unset return 501.

| Stage | `type` | Behavior |
|-------|--------|----------|
| `object_locator` | `grounding-dino-sam2` | locates objects with Grounding DINO and SAM 2 |
| `object_locator` | `sam3` | locates objects with SAM 3 |
| `text_locator` | `craft` | locates text with CRAFT |
| `inpainter` | `big-lama` | fills the targets from their surroundings |
| `inpainter` | `osor` | removes objects with their shadows and reflections with OSOR |
| `inpainter` | `gpt-image` | edits through the OpenAI image edit API, given `OPENAI_API_KEY` |
| `inpainter` | `qwen-image-edit` | edits with Qwen-Image-Edit and an object remover LoRA |
| `refiner` | `sdxl-inpainting` | redraws what the inpainter changed with SDXL-Inpainting |
| `matting` | `vitmatte` | mattes the edges of what `/v1/background` keeps with ViTMatte |
| `geometry` | `moge` | estimates depth with MoGe-2 |
| `harmonizers` | `pct-net` | matches the colors of what `/v1/background` keeps with PCT-Net |
| `harmonizers` | `ic-light` | relights what `/v1/background` keeps with IC-Light |
| `upscalers` | `real-esrgan` | upscales with Real-ESRGAN |
| `upscalers` | `swinir` | upscales with SwinIR |
| `enhancers` | `decisions` | decides corrections through the OpenAI Decisions API, given `OPENAI_API_KEY` |
| `enhancers` | `clef` | decides corrections with Clef |

| Setting | On | Effect |
|---------|----|--------|
| `upscaler` | a pipeline | upscales what the inpainter or the refiner draws smaller than the area it fills |
| `harmonizers` | a pipeline | harmonizers run in order, none by default |
| `redetect: true` | `remove` | removes objects in rounds, locating the rest again after each |
| `remove_additions: true` | `remove`, with `sdxl-inpainting` | also removes what the refiner adds |
| `whole_image: true` | `remove`, `replace` or `insert`, with `gpt-image` or `qwen-image-edit` | sends the whole image rather than the area around the targets |
| `erosion`, `inlier_meters`, `iterations`, `samples` | `surface`, with `geometry` | tune the plane fit |
| `loras` | `sdxl-inpainting` | LoRA files merged into `base_model` at startup |
| `timestep_spacing` | `sdxl-inpainting` | overrides the scheduler's, such as `trailing` for distilled LoRAs |
| `seed` | `osor` or `sdxl-inpainting` | fixes the noise of each request |
| `keep_on_device: false` | most stages | keeps models in CPU memory except while they run |
| `dtype` | most stages | `float32` by default, or `float16` or `bfloat16` |

### Precision comparison

Running each model alone on an NVIDIA RTX 4000 SFF Ada (20GB) gave the peak GPU memory, the time and the agreement with `float32` below, as the median over the photos and, in parentheses, the worst.

| Model | `float32` | `float16` | `bfloat16` |
|-------|-----------|-----------|------------|
| SAM 3 | 3.96GiB, 2.42s | 2.12GiB, 0.70s, IoU 0.9997 (0.9992) | 2.12GiB, 0.68s, IoU 0.9979 (0.9531) |
| MM-Grounding-DINO large and SAM 2.1 large | 8.01GiB, 1.92s | 4.02GiB, 0.83s, IoU 0.9989 (0.9565) | 4.04GiB, 0.81s, IoU 0.9779 (0) |
| MM-Grounding-DINO base and SAM 2.1 large | 2.99GiB, 0.90s | 1.51GiB, 0.33s, IoU 0.9987 (0.9485) | 1.54GiB, 0.32s, IoU 0.9859 (0.8966) |
| Grounding DINO base and SAM 2.1 large | 2.99GiB, 0.89s | 1.51GiB, 0.34s, IoU 0.9990 (0.8939) | 1.54GiB, 0.32s, IoU 0.9886 (0.2486) |
| CRAFT | 0.84GiB, 0.11s | 0.65GiB, 0.07s, IoU 1.0000 (0.9988) | 0.65GiB, 0.07s, IoU 1.0000 (0.6296) |
| OSOR | 11.26GiB, 1.01s | 5.87GiB, 0.47s, 57.1dB | 5.87GiB, 0.45s, 47.7dB |
| SDXL-Inpainting | 16.84GiB, 28.9s | 8.96GiB, 8.2s, 61.1dB | 8.96GiB, 7.8s, 51.6dB |
| Real-ESRGAN general x4v3 | 0.12GiB, 0.04s | 0.07GiB, 0.03s, 59.9dB (59.3dB) | 0.07GiB, 0.02s, 53.0dB (52.0dB) |
| ViTMatte base Distinctions-646 | 2.85GiB, 0.88–3.18s | 1.43GiB, 0.51–1.75s, 79.4dB (71.2dB) | 1.43GiB, 0.51–1.75s, 62.4dB (55.6dB) |
| PCT-Net ViT | 0.57GiB, 0.07–0.16s | 0.57GiB, 0.05–0.14s, 62.1dB (61.5dB) | 0.57GiB, 0.05–0.14s, 53.6dB (52.1dB) |
| IC-Light fbc with Realistic Vision v5.1 | 9.32GiB, 41.5–58.0s | 8.43GiB, 11.6–15.5s, 59.0dB (56.2dB) | 5.20GiB, 11.3–14.8s, 48.8dB (45.2dB), and 3.35GiB with `keep_on_device: false` |
| Qwen-Image-Edit-2511 | not run, beyond 20GB | rejected by `dtype` | weights of 16.6GB and 13.2GB for the text encoder and the transformer |
| big-lama | runs | fails, as cuFFT takes only power-of-two sizes in half precision | fails, as its TorchScript casts inputs to `float32` |
| SwinIR-L | runs | rejected by spandrel | fails on tiles other than 64px |

Removing furniture end to end, neither half precision did consistently better than `float32`, but MM-Grounding-DINO base in `bfloat16` left a side table and a chair that `float16` and `float32` remove.

### Inpainter comparison

Removing chairs and sofas from interior photos on the same GPU gave the results below.

| Model | `type` | Weights license | Commercial use | Result | Time per photo |
|-------|--------|-----------------|----------------|--------|----------------|
| OSOR (SDXL-Inpainting) | `osor` | CreativeML Open RAIL++-M | Yes, within the license's use restrictions | removes sofas and people cleanly with their shadows, but also removes table legs behind chairs | 8–45s |
| RORem | none, removed | Apache-2.0, fine-tuned from CreativeML Open RAIL++-M | Yes, within CreativeML Open RAIL++-M's use restrictions | leaves semi-transparent remnants of chairs and blocky smudges on floors | 84–220s |
| Qwen-Image-Edit-2511 with an object remover and an 8-step Lightning LoRA | `qwen-image-edit` | Apache-2.0 | Yes | redraws table legs hidden behind chairs, but redraws sofas as other sofas | 88–101s |
| Qwen-Image-Edit-2511 with the same LoRAs, given the whole image | `qwen-image-edit` with `whole_image: true` in `remove` | Apache-2.0 | Yes | leaves fewer remnants, but still redraws furniture as other furniture in 3 of the photos `e2e.sh` sends and keeps a sofa in 1 | 72–81s |
| ObjectClear | none, removed | NTU S-Lab License 1.0 | No | redraws table legs and table settings hidden behind chairs, but keeps people lying on sofas | 115–160s |
| FLUX.2 [klein] 4B with an object remover LoRA | none, not added | Apache-2.0 | Yes | removes almost nothing, or redraws chairs and sofas as other chairs and sofas | 16–25s |
| big-lama | `big-lama` | Apache-2.0 | Yes | not compared | |
| GPT Image | `gpt-image` | OpenAI API terms | Not checked | leaves the shapes of the targets as patches in 5 of the photos `e2e.sh` sends and keeps a sofa in 1 | 30–36s |
| GPT Image, given the whole image | `gpt-image` with `whole_image: true` in `remove` | OpenAI API terms | Not checked | removes every target without seams in 5 of the photos `e2e.sh` sends, but keeps a sofa and redraws a kitchen island in 1 | 31–35s |

### Object locator comparison

Removing the furniture `e2e.sh` names from 26 photos of properties listed on LIFULL HOME'S through the `quality` pipeline gave the results below.

| Model | `type` | Weights license | Commercial use | Result | Time per photo |
|-------|--------|-----------------|----------------|--------|----------------|
| Grounding DINO base | `grounding-dino-sam2` | Apache-2.0 | Yes | removes kitchen islands in 5 photos, and leaves chairs or sofas in 2 | 0.4–0.7s |
| Grounding DINO base on overlapping 800px tiles as well | none, not added | Apache-2.0 | Yes | finds more boxes, not compared end to end | 1.5–2.1s |
| MM-Grounding-DINO base | `grounding-dino-sam2` | Apache-2.0 | Yes | better than Grounding DINO base in 11 photos and worse in 5, but removes pendant lights, closet doors or a kitchen in 4 | 0.3–0.7s |
| MM-Grounding-DINO large | `grounding-dino-sam2` | Apache-2.0 | Yes | runs out of memory beside OSOR in `float32`, and in `bfloat16` removes a window from an empty room | 1.2–1.4s |
| LLMDet large | none, not added | Apache-2.0 | Yes | boxes ceiling lights as `floor lamp` and kitchen cabinets as `shelf` | 1.3–1.5s |
| OWLv2 large | none, not added | Apache-2.0 | Yes | scores furniture lower than the others and boxes it several times over | 1.1s |
| OmDet-Turbo Swin-T | none, not added | Apache-2.0 | Yes | boxes ceiling lights as `floor lamp` and a dining table only in part | 0.04s |
| Florence-2 large, given one phrase at a time | none, not added | MIT | Yes | boxes every phrase in every photo whether present or not, with no score to drop them by | 1.7–1.8s |
| YOLOE-26 L | none, not added | AGPL-3.0 | Yes, within AGPL-3.0's terms | boxes no table, tv stand or floor lamp, and a plant in only one photo | 0.01–0.02s |
| Qwen3-VL 4B Instruct, asked for every phrase in one prompt | none, not added | Apache-2.0 | Yes | boxes furniture tightly, but boxes ceiling lights or an air conditioner as `floor lamp`, with no score to drop them by | 19–33s |
| Rex-Omni | none, not added | IDEA License 1.0, fine-tuned from Qwen2.5-VL 3B under the Qwen Research License | No | boxes ceiling lights as `floor lamp`, kitchen cabinets as `shelf` and a kitchen island as `tv stand` | 6.0–8.9s |
| OV-DINO Swin-T | none, not added | Apache-2.0 | Yes | not compared, as it needs Detectron2 built against PyTorch 1.13.1 and CUDA 11.6 | |
| DINO-X and Grounding DINO 1.5 Pro | none, not added | Not released, served on DeepDataSpace given an API token | Not checked | not compared | |
| SAM 3 in `bfloat16` | `sam3` | SAM License, gated on Hugging Face | Yes, within the license's use restrictions | better than MM-Grounding-DINO base in 8 photos and worse in 11, leaving floor lamps, plants and TV stands | 0.7s |

### Text locator comparison

Masking text in the photos `e2e.sh` sends, with three lines of Japanese and English drawn over each, gave the results below.

| Model | `type` | Weights license | Commercial use | Result | Time per photo |
|-------|--------|-----------------|----------------|--------|----------------|
| CRAFT | `craft` | MIT | Yes | masks every drawn line glyph by glyph and the lettering of the logo in one photo, and nothing else | 0.09–0.13s |
| PP-OCRv6 small det | none, not added | Apache-2.0 | Yes | masks every drawn line and the lettering of the logo as boxes, but also a small box in a kitchen | 0.02–0.04s |
| PP-OCRv6 medium det | none, not added | Apache-2.0 | Yes | masks every drawn line and the lettering of the logo as boxes, but also a dining set | 0.06–0.11s |
| PP-OCRv5 server det | none, not added | Apache-2.0 | Yes | masks every drawn line and the lettering of the logo as boxes, but also a kitchen island and a ventilation grille | 0.04–0.05s |
| Florence-2 large with `<OCR_WITH_REGION>` | none, not added | MIT | Yes | leaves out red Japanese lines in 2 photos and masks spots without text in 4 | 0.16–0.55s |
| docTR DBNet ResNet-50 | none, not added | Apache-2.0 | Yes | leaves out most red Japanese lines in 2 photos, and masks the logo's mark and a ventilation grille | 0.04–0.06s |

### Refiner comparison

Redrawing what OSOR changed in the same photos gave the results below.

| Model | `type` | Weights license | Commercial use | Result | Time per refinement |
|-------|--------|-----------------|----------------|--------|---------------------|
| SDXL-Inpainting | `sdxl-inpainting` | CreativeML Open RAIL++-M | Yes, within the license's use restrictions | restores the floor grain OSOR smears | 8–10s |
| big-lama | none, not added | Apache-2.0 | Yes | draws vertical stripes | |
| SDXL-Inpainting with ControlNet tile | none, not added | Apache-2.0, used with SDXL-Inpainting under CreativeML Open RAIL++-M | Yes, within CreativeML Open RAIL++-M's use restrictions | draws outlets at a conditioning scale of 0.5, and at 1.0 keeps the remnants OSOR leaves | 10.0–10.3s |
| SDXL-Inpainting with IP-Adapter Plus ViT-H | none, not added | Apache-2.0, used with SDXL-Inpainting under CreativeML Open RAIL++-M | Yes, within CreativeML Open RAIL++-M's use restrictions | draws outlets, switches, shelves or dark objects on floors in 4 of 6 photos | 7.4–7.6s |
| SDXL with ControlNet Union ProMax tile | none, not added | Apache-2.0, used with SDXL under CreativeML Open RAIL++-M | Yes, within CreativeML Open RAIL++-M's use restrictions | keeps the remnants OSOR leaves at a conditioning scale of 1.0, and draws outlets at 0 | 10.0–10.6s |

### Matting comparison

Matting the people `person.` locates in the photos `e2e.sh` sends to `/v1/background`, and in a photo of three women with long hair before a crowd, gave the results below.

| Model | `type` | Weights license | Commercial use | Result | Time per photo |
|-------|--------|-----------------|----------------|--------|----------------|
| SAM 2.1 large's mask as it is | none, without `matting` | Apache-2.0 | Yes | cuts hair along a hard edge and leaves holes | |
| ViTMatte small Distinctions-646 | none, not added | Apache-2.0 | Yes | mattes hair as ViTMatte base does | 0.40–1.32s |
| ViTMatte base Distinctions-646 | `vitmatte` | Apache-2.0 | Yes | keeps strands of hair semi-transparent and closes the holes SAM 2.1 leaves | 0.51–1.75s |
| ViTMatte base Composition-1k | none, not added | Apache-2.0 | Yes | mattes hair as ViTMatte base Distinctions-646 does, whose weights alone come as safetensors | |
| BiRefNet-matting | none, not added | MIT | Yes | keeps objects `person.` leaves out and parts of the people behind, with no prompt to choose what it keeps | 0.21s at 1024px after the first photo |
| BRIA RMBG-2.0 | none, not added | CC BY-NC 4.0 | No, without an agreement with BRIA | not compared | |

ViTMatte left hair alike with `trimap_width` 10 and 20 on photos 1920 pixels wide, while 40 took in a bench behind the women.

### Harmonizer comparison

Adjusting the people matted as above to the backgrounds `qwen-image-edit` drew for them gave the results below.

| Model | `type` | Weights license | Commercial use | Result | Time per photo |
|-------|--------|-----------------|----------------|--------|----------------|
| Mean and standard deviation in Lab matched halfway to the background's | none, not added | No weights | Yes | washes out or darkens people where clothes and backgrounds differ in more than light | |
| PCT-Net ViT | `pct-net` | MPL-2.0 | Yes | matches colors without redrawing any detail, but leaves the direction of light as it was | 0.05–0.14s |
| IC-Light fbc with Realistic Vision v5.1, taken as it draws | none, not added | CreativeML Open RAIL-M | Yes, within the license's use restrictions | relights people, but redraws and breaks faces | 11.5–16.3s |
| IC-Light fbc with Realistic Vision v5.1, taking the smooth change in each color it draws | none, not added | CreativeML Open RAIL-M | Yes, within the license's use restrictions | keeps detail, but casts colors on people | 11.5–16.3s |
| IC-Light fbc with Realistic Vision v5.1, taking the smooth change in luminance it draws | `ic-light` | CreativeML Open RAIL-M | Yes, within the license's use restrictions | keeps detail and colors while shading, but alone leaves people gray before a sunset | 11.3–14.8s |
| IC-Light V2 | none, not added | Not released, served on Hugging Face Spaces | Not checked | not compared | |
| Harmonizer | none, not added | CC BY-NC-SA 4.0 | No | not compared | |
| DucoNet | none, not added | None given | No | not compared | |
| INR-Harmonization | none, not added | Apache-2.0 | Yes | not compared | |

| `harmonizers` | Result | Time per request through `qwen-image-edit` |
|---------------|--------|--------------------------------------------|
| `pct-net`, then `ic-light`, as `config.yaml` takes | warms and shades people before a sunset, but darkens people before bright backgrounds | 71–75s against 62–66s without harmonizers |
| `ic-light`, then `pct-net` | leaves people brighter, but flattens the shading `ic-light` draws | |

### Upscaler comparison

Enlarging the photos `e2e.sh` sends four times, after shrinking them to a quarter, gave the results below, where the PSNR for Lanczos is 28.59dB.

| Model | `type` | Weights license | Commercial use | Result | Time per photo |
|-------|--------|-----------------|----------------|--------|----------------|
| SwinIR-L trained on real-world degradations | `swinir` | Apache-2.0 | Yes | draws edges sharpest, but draws streaks over rugs, at a PSNR of 27.99dB | 2.2–5.4s |
| BSRGAN | none, not added | Apache-2.0 | Yes | draws edges softer than SwinIR-L, at a PSNR of 28.19dB | 0.6–1.1s |
| Real-ESRGAN x4plus | none, not added | BSD-3-Clause | Yes | draws edges softer than SwinIR-L, at a PSNR of 27.80dB | 0.5–1.5s |
| Real-ESRGAN general x4v3 | `real-esrgan` with `denoise_strength: 1` | BSD-3-Clause | Yes | draws edges softer than SwinIR-L and paints rugs flat, at a PSNR of 27.29dB | 0.03–0.09s |
| Real-ESRGAN general x4v3 weighed against its weights trained without denoising | `real-esrgan` | BSD-3-Clause | Yes | keeps more of the weave of rugs the lower `denoise_strength` is, at a PSNR of 27.70dB at 0.5, 27.95dB at 0.2 and 28.05dB at 0 | |
| SwinIR-M trained on bicubic downscaling, x4 and x2 | none, not added | Apache-2.0 | Yes | brings JPEG blocks out as a grid, at a PSNR of 31.10dB | |

Below 1.5 times, Lanczos kept more detail than `real-esrgan`.

### Enhancer comparison

Sending photos on Wikimedia Commons through `decisions` gave the results below, where two other models compared each changed photo with its original side by side.

| `strength` | Of 112 photos meant to stay as they are, changed | Of 197 interiors, changed | Preferred by both over the original | Original preferred by both |
|------------|------|------|------|------|
| 0 | 0 | 25 | 9 | 0 |
| 0.25 | 1, a backlit gallery whose shadows it opened | 23 | 13 | 2 |
| 0.5 | 1, the same gallery | 23 | 10 | 0 |
| 1 | 1, the same gallery | 24 | 13 | 4 |

| Photos | Correction above 0 |
|--------|----------------------|
| A wall lit by a lamp | turned cyan by the white balance |
| Dark rooms showing grain | washed out, with windows blown out |

Comparing `decisions` with `clef` over 122 photos gave the results below, where Clef-Flash answers far lower than the Decisions API.

| Enhancer | `prefer_threshold` | Of the 47 meant to stay, changed | Of the other 75, changed | Preferred by both over the original | Original preferred by both |
|----------|--------------------|------|------|------|------|
| `decisions` | 0.5 | 1, a church at night | 6 | 0 | 1, a dark kitchen whose grain it lifted |
| `clef` | 0.5 | 0 | 0 | 0 | 0 |
| `clef` | 0.12 | 2, a backlit sign and the same church | 6 | 1 | 0 |
| `clef` | 0.1 | 2, the same | 11 | 2 | 0 |
| `clef` | 0.08 | 2, the same | 15 | 2 | 1 |

## Development

`make download` fetches the models and needs `HF_HUB_TOKEN` of an account granted access to SAM 3.

```sh
$ export HF_HUB_TOKEN=<value>
$ make download
$ make dev
```

### E2E Testing

`make e2e` sends sample photos to every endpoint through each pipeline, upscaler and enhancer, and writes the results to `results/{name}/`.
`PIPELINES` and `ENDPOINTS` narrow the run to the entries and endpoints they name, separated by spaces.

```sh
$ export OPENAI_API_KEY=<value>
$ make e2e
$ make e2e PIPELINES="cpu quality-sam3"
$ make e2e PIPELINES=qwen-image-edit ENDPOINTS="replace insert"
```

### LoRA Training

The targets below train a LoRA for the refiner in `DATASET_DIRECTORY` (by default `~/.cache/meegeren-lora`), and `quality-lora` in `config.yaml` fails to start until `make train` writes it.

| Target | Effect |
|--------|--------|
| `make collect` | downloads photos of empty rooms |
| `make segment` | masks walls and floors |
| `make review` | writes `review.html` for rejecting photos into `rejected.txt` |
| `make judge` | judges the photos through the OpenAI Decisions API |
| `make nhr` | picks room edits from [NHR-Edit](https://huggingface.co/datasets/iitolstykh/NHR-Edit) |
| `make train` | trains the LoRA |

```sh
$ make collect
$ make segment
$ make review
$ export OPENAI_API_KEY=<value>
$ make judge
$ make nhr
$ DEVICE=cuda make train
$ make e2e PIPELINES="quality quality-lora" ENDPOINTS=remove
```

## Deployment

`cluster/manifests/meegeren` runs each pipeline but `quality-lora` and each enhancer as a Knative Service, and routes requests to `http://meegeren.meegeren.svc.cluster.local` by the first row below that matches.

| Request | Pipeline |
|---------|----------|
| `/v1/upscale` | none, `real-esrgan` alone |
| `/v1/enhance?enhancer=clef` | none, `clef` alone |
| `/v1/enhance` | none, `decisions` alone |
| `?pipeline=gpt-image-edit` | `gpt-image` |
| `?pipeline={name}`, but `quality-lora` | `{name}` |
| `/v1/insert`, `/v1/replace`, `/v1/background`, `/v1/surface` | `qwen-image-edit` |
| anything else | `quality` |

A request restyling with `gpt-image` names it in `pipeline`, as the routing cannot read `restyle=true` in the form body.

```sh
$ make download MODEL_DIRECTORY=/srv/nfs/.cache/meegeren
$ curl -sSf -F image=@photo.jpg -F 'prompt=sofa.' -F 'content=navy blue velvet' -F restyle=true -o restyled.png 'http://meegeren.meegeren.svc.cluster.local/v1/replace?pipeline=gpt-image'
```

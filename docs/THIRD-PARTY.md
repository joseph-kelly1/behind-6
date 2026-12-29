# Bundled code and model

Keep the [project license](../LICENSE) and all three notices below with a source release. The paths in each table start at the upstream repository root and the Behind 6 repository root. The revisions link to the exact source trees.

## Ball model

[Fast Volleyball Tracking Inference at c3864156a4dfbd5af3f00f427ab0fc4bfe7af5b5](https://github.com/asigatchov/fast-volleyball-tracking-inference/tree/c3864156a4dfbd5af3f00f427ab0fc4bfe7af5b5) by Alexander Sigatchov. The [MIT notice](../starter/fast.LICENSE) includes the ONNX weights.

| Upstream | Behind 6 | Change |
| --- | --- | --- |
| `models/VballNetFastV1_seq9_grayscale_233_h288_w512.onnx` | `starter/fast.onnx` | Renamed only |
| `LICENSE` | `starter/fast.LICENSE` | Renamed only |

The SHA256 checksum of `starter/fast.onnx` is `a37d2f082c1821c31da10b4d3356788ed8ec0e1ba1c7d4fcbaf69f76925b0ff8`. Check a release from its root directory.

```sh
printf '%s  %s\n' a37d2f082c1821c31da10b4d3356788ed8ec0e1ba1c7d4fcbaf69f76925b0ff8 starter/fast.onnx | sha256sum --check
```

## Clip Maker

[Clip Maker at e246619474da5931d334c8abe15ac9768ca2cf86](https://github.com/ThomasAckermann/clip_maker/tree/e246619474da5931d334c8abe15ac9768ca2cf86) by Thomas Ackermann. Keep the [MIT notice](../starter/clip_maker/LICENSE).

| Upstream | Behind 6 | Change |
| --- | --- | --- |
| `clip_maker/tracker.py` | `starter/clip_maker/tracker.py` | None |
| `clip_maker/segmenter.py` | `starter/clip_maker/segmenter.py` | None |
| `clip_maker/extractor.py` | `starter/clip_maker/extractor.py` | Imports `imageio_ffmpeg` and calls `get_ffmpeg_exe()` to find FFmpeg |
| `tests/test_segmenter.py` | `starter/test_segmenter.py` | None |
| `LICENSE` | `starter/clip_maker/LICENSE` | None |

The [local adapter](../starter/analyze.py) loads the bundled weights directly. It supplies nine frames per batch and discards the extra output frames when it pads a short final batch. It uses the upstream heatmap decoder and bypasses the model downloader.

## Volleyball Analysis

[Volleyball Analysis at 060b3b69c4c5896ebcdeff2de3bfd7bc825b35d5](https://github.com/DL-Volleyball-Analysis/volleyball-analysis/tree/060b3b69c4c5896ebcdeff2de3bfd7bc825b35d5) by Liang Yu-Jia. Keep the [MIT notice](../starter/vball/LICENSE).

| Upstream | Behind 6 | Change |
| --- | --- | --- |
| `src/vball/court.py` | `starter/vball/court.py` | None |
| `src/vball/stats.py` | `starter/vball/stats.py` | None |
| `tests/test_stats.py` | `starter/test_stats.py` | None |
| `LICENSE` | `starter/vball/LICENSE` | None |

## Player models

The repository does not hold these files. `python -m vision.models` downloads them to the `models` folder and checks each one against the SHA256 checksum in [vision/models.py](../vision/models.py). The container image includes them, so keep both licenses with an image you share.

| Model | Source | License | Use |
| --- | --- | --- | --- |
| YOLOX-s | [YOLOX release 0.1.1rc0](https://github.com/Megvii-BaseDetection/YOLOX/releases/tag/0.1.1rc0) | [Apache 2.0](https://github.com/Megvii-BaseDetection/YOLOX/blob/main/LICENSE) | Find people |
| PP-OCRv6 tiny text recognition | [PaddlePaddle on Hugging Face](https://huggingface.co/PaddlePaddle/PP-OCRv6_tiny_rec_onnx) | Apache 2.0, from the model page | Read jersey numbers |

## Release checks

Compare each file with its pinned revision before changing a dependency. Run the [starter checks](../starter/README.md#checks) and the [sample film check](SAMPLE-CHECK.md) after updating the model. Record changes to the checksum and any edits in this inventory.

The application generates the fictional film on first use. A source release excludes club footage, club data and installed dependencies. Check the notices for any dependency or binary you add to a distribution, including FFmpeg.

# Face spike S1: runtime, speed, frozen size

Branch `spike/faces-runtime`, code in `spikes/faces/runtime/` (throwaway). Plan spikes 1, 4 (photo speed) and 6 (Linux part). Run on 2026-11-28.

Machine: AMD Ryzen 3 5300U (4 cores / 8 threads), WSL2, Linux x86_64, Python 3.12.
**The machine was shared with five other agents: load average was 6 to 12 on 8 CPUs during every run.** Treat every timing as noisy, good for ratios and rough size, not for absolute promises. Where a table says "min" it is the best of 15 runs, which is closest to an idle machine. Windows and the author's real laptop were not measured.

Versions: onnxruntime 1.32.0, opencv-python-headless 5.1.0 (the OpenCV 5.x line), numpy 2.5.5, Pillow 13.0.0, pi-heif, PyInstaller from `uv run --with`.

## 1. Models and samples

Downloaded into `/home/frontier/projects/imagory/.face-models/` (git-ignored, not committed).

| File | Bytes | SHA-256 | Source |
|---|---|---|---|
| `face_detection_yunet_2023mar.onnx` | 232,589 | `8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4` | OpenCV model zoo, `models/face_detection_yunet/` |
| `face_recognition_sface_2021dec.onnx` | 38,696,353 | `0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79` | OpenCV model zoo, `models/face_recognition_sface/` |

Fetched from `https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/<dir>/<file>` (the zoo stores them in Git LFS; the plain `github.com/.../raw/` URL stalled). SFace is 38.7 MB, 35.9 MB gzipped (it does not compress). The plan says "about 37 MB": fine.

Sample images (Wikimedia Commons `Special:FilePath/<name>?width=1600`, licences read from the Commons API):

| File | Commons name | Licence |
|---|---|---|
| `obama1.jpg` | Official_portrait_of_Barack_Obama.jpg | CC BY 3.0 (Pete Souza) |
| `obama2.jpg` | President_Barack_Obama.jpg | Public domain |
| `biden1.jpg` | Joe_Biden_official_portrait_2013.jpg | Public domain |
| `biden2.jpg` | Official_portrait_of_Vice_President_Joe_Biden.jpg | Public domain |
| `merkel.jpg` | Angela_Merkel_2019_(cropped).jpg | CC BY-SA 4.0 |
| `macron.jpg` | Emmanuel_Macron_in_2019.jpg | Public domain |
| `solvay1927.jpg` | Solvay_conference_1927.jpg | Public domain (29 people, grayscale) |

Two same-person pairs (Obama, Biden), two singletons, one group. These are small samples, enough for runtime agreement but not for threshold work (S4 does that on the author's photos).
`test_data/test_plain` is read-only here and was only read. Its JPEGs are generated images (mean about 1 MP, no faces), so they measure decode plus detect on face-free images only. For phone-like decode cost I made 7 upscaled 12 MP (4032 px) JPEGs from the samples in the scratchpad (`make_big.py`, not committed).

## 2. Findings that change the plan

1. **The YuNet ONNX only accepts 640x640 in ONNX Runtime.** Its declared input shape is fixed (`[1,3,640,640]`) and ORT refuses anything else. The graph itself is size-agnostic (every Reshape uses `-1`, Resize uses constant scales), so editing only the declared shapes (`dim_param` on H, W and on the output lengths, `patch_dynamic.py`) makes 768x1024, 1024x1024 and 1600x1216 inputs run, and detections are identical to OpenCV (below). OpenCV hides this because `FaceDetectorYN.setInputSize` handles it. Pipeline A therefore ships a **patched copy of YuNet** (a 200 KB file, MIT; the patch is a one-time build step, needs the `onnx` package at build time only, not at run time), or letterboxes into 640x640, which would lose small faces.
2. **Alignment: Pillow's affine transform is shifted half a pixel from OpenCV's.** Pillow puts pixel (0,0) at [0,1), OpenCV at 0. Without a fix, embeddings from A and B agree only at cosine 0.97 on large faces. With `c += 0.5 - 0.5*(a+b)` (same for the second row) the aligned crops differ by 0.5 grey level on average and the embeddings agree at **0.9998 to 0.9999**. The least-squares similarity transform written in NumPy (Umeyama, 20 lines) matches OpenCV's alignCrop exactly (crop identical to `cv2.warpAffine` with my matrix, cosine 1.0000).
3. **Large faces vanish at large decode sizes.** YuNet finds no face in tight portraits at 1,600 px and above where the face is 400 px or more across (2 of the 6 portraits missed at 1,600, 3 of 6 at 2,048; all 6 found at 1,024). Groups go the other way (below). A single fixed size is therefore a compromise; running 1,024 and then also 1,600 or 2,048 on photos that found few faces, or a pyramid, is something S4 should test on real photos. Both pipelines miss exactly the same faces, so this is the model, not the runtime.
4. **ORT runs SFace about twice as slow as OpenCV's DNN module**, while it runs YuNet as fast or faster. See section 4.

## 3. Agreement of A and B

Same decoded RGB input to both (Pillow, draft mode, `exif_transpose`, bilinear shrink), YuNet score threshold 0.9, NMS 0.3, top-k 5000 (zoo defaults).

| Max edge | Images | Faces A | Faces B | Matched (IoU > 0.5) | Min IoU | Max landmark difference | Min cosine A vs B |
|---|---|---|---|---|---|---|---|
| 1,024 | 7 | 25 | 25 | 25 | 1.000 | 0.00 px | 0.9995 |
| 1,600 | 7 | 30 | 30 | 30 | 1.000 | 0.00 px | 0.9994 |
| 2,048 | 7 | 31 | 31 | 31 | 1.000 | 0.00 px | 0.9996 |

The decode code is shared, so this tests the model runners, post-processing, alignment and embedding. Detection is bit-for-bit the same box and landmarks; embeddings differ only by Pillow vs OpenCV interpolation.

Faces found on the Solvay group photo (29 people, many small): 19 at 1,024, 26 at 1,600, 28 at 2,048.

Same person vs different people (largest face of each portrait, max edge 1,024, where all six were found):

| | Pipeline A | Pipeline B |
|---|---|---|
| Biden vs Biden | 0.961 | 0.961 |
| Obama vs Obama | 0.806 | 0.807 |
| Different people (13 pairs): mean, max | 0.134, 0.250 | 0.135, 0.251 |

Same-person pairs sit far above the plan's thresholds (suggest 0.33, join 0.45, group 0.40) and different people far below, on frontal official portraits. That is the easy case: it says nothing about children, profiles or old photos.

## 4. Speed

All single process. "Min" and "median" are of 15 runs, with an input of a 12 MP JPEG (`biden1`, one face) and the Solvay photo for per-face embedding. Load average 6 to 8 when these ran.

### Per step, 1 intra-op thread

| Step | A min / median | B min / median |
|---|---|---|
| Decode 12 MP JPEG to 1,024 (draft mode) | 89 / 97 ms | 70 / 76 ms |
| Decode to 1,600 | 118 / 129 ms | 74 / 83 ms |
| Decode to 2,048 | 374 / 414 ms | 229 / 288 ms |
| YuNet at 1,024 (819x1,024) | 61 / 76 ms | 69 / 81 ms |
| YuNet at 1,600 (1,280x1,600) | 152 / 170 ms | 244 / 260 ms |
| YuNet at 2,048 (1,639x2,048) | 220 / 253 ms | 330 / 347 ms |
| Align + embed, one face | 54 / 70 ms | 25 / 33 ms |
| Align + embed, per face on a 27-face photo | 50.6 ms | 29.9 ms |

### Per step, 7 intra-op threads

| Step | A min / median | B min / median |
|---|---|---|
| YuNet at 1,024 | 52 / 70 ms | 36 / 39 ms |
| YuNet at 1,600 | 94 / 113 ms | 94 / 106 ms |
| YuNet at 2,048 | 110 / 127 ms | 191 / 269 ms |
| Align + embed, one face | 21 / 31 ms | 13 / 15 ms |
| Per face on a 27-face photo | 23.2 ms | 9.7 ms |

The decode rows are not threaded (Pillow), so their differences between A and B are noise from the shared machine (the code is identical); read them as 70 to 120 ms at 1,024 and 75 to 130 ms at 1,600 for a 12 MP photo, and 230 to 400 ms at 2,048.

### Photos per second, whole pipeline (decode + detect + align + embed), from `bench.py`

Noisier than the table above (it runs whole sets under load 7 to 12). Photos per second:

| Set | Edge | A, 1 thread | B, 1 thread | A, 7 threads | B, 7 threads |
|---|---|---|---|---|---|
| `test_plain` (40 face-free, about 1 MP) | 1,024 | 8.6 | 10.0 | 10.2 | 7.6 |
| | 1,600 | 9.2 | 8.4 | 10.1 | 8.4 |
| | 2,048 | 9.4 | 8.5 | 9.9 | 7.0 |
| Samples (7 images, 25 to 31 faces in total, 19 to 28 of them in one photo) | 1,024 | 1.6 | 2.9 | 1.4 | 3.8 |
| | 1,600 | 1.3 | 1.4 | 1.0 | 3.3 |
| | 2,048 | 1.4 | 1.2 | 1.3 | 2.1 |
| 12 MP versions of the samples | 1,024 | 2.5 | 2.3 | 2.2 | 3.9 |
| | 1,600 | 1.2 | 1.5 | 1.4 | 2.4 |
| | 2,048 | 1.2 | 0.7 | 0.7 | 1.9 |

The sample sets are dominated by the 19 to 28 faces of the Solvay photo, which makes them embed-heavy. A normal library is one or two faces per photo, so the per-step table is the better guide.

### What this means

- With 1 and 2 faces per photo at max edge 1,024 on a 12 MP JPEG, one process spends roughly A: 90 + 65 + 55 to 110 = 210 to 265 ms, B: 70 + 70 + 25 to 50 = 165 to 190 ms. That is about 4 to 5 photos per second per single-thread process. **Extrapolation, not measured:** with 7 worker processes at 60 to 70% parallel efficiency that is 17 to 24 photos per second, so about 1.2 to 1.6 hours per 100,000 photos on this CPU if the CPU were otherwise idle. At 1,600 px it is roughly 1.6 times slower. The real number comes from the phase 3 run on an idle machine.
- Multi-threading inside one process helps the models (YuNet at 1,600: 152 to 94 ms in A; embed per face 51 to 23 ms in A, 30 to 10 ms in B) but not decode. Seven single-thread worker processes are the better use of 7 cores than one process with 7 threads, because decode is the single largest cost at 1,024 and is not threaded.
- Decode at 2,048 from a 12 MP JPEG is 2 to 4 times slower than at 1,024. Draft mode can only scale by 1/2, 1/4 or 1/8, so a 4,032 px photo is decoded at 1/4 (1,008 px, too small) or at 1/2 (2,016 px) and Pillow then resizes; at 1,024 the 1/2 and 1/4 scales are both usable and the decoder reads far fewer pixels. (My reading of the numbers, not separately measured.)
- Peak RSS of a process with both models loaded: 480 to 580 MB in the bench (includes holding 12 MP decode buffers); the hello-world frozen helpers: A 154 MB, B 189 MB. Seven workers of about 200 to 500 MB each is 1.5 to 3.5 GB: **the worker count and the memory budget matter on small machines** (phase 3 should cap workers by free memory, or decode with draft mode down to the target edge in the worker, which keeps buffers small).
- A tried fix for SFace's slowness in ORT, `patch_sface.py`: the zoo model lists all 174 weights as graph inputs (ORT warns it "may prevent some graph optimizations"). Removing them from the inputs gives about 15 to 20% faster embedding (50 to 40 ms single thread, 28 to 24 ms with 7), but the output on a random input differs by cosine 0.85 to 0.88 from the original. I did not chase why (a random noise input is not a real face) and did not check it on real crops, so **do not adopt it without checking**; even with it A would still be slower than B at embedding.

## 5. Frozen size on Linux

PyInstaller `--onedir` of a hello-world helper that imports its libraries and runs SFace once on a blank crop (`helper_a.py`, `helper_b.py`), `--collect-all pi_heif`. Built with the uv-provided CPython 3.12.

| Helper | Folder | Files | `.tar.gz` | `.zip` | Cold start | Warm start (median of 5) | Peak RSS |
|---|---|---|---|---|---|---|---|
| Baseline: numpy + Pillow + pi-heif | 106.2 MB | 83 | 37.8 MB | 37.8 MB | 0.31 s | 0.29 s | 49 MB |
| **A:** onnxruntime 1.32.0 + the baseline | 142.9 MB | 85 | 51.5 MB | 51.5 MB | 0.58 s | 0.56 s | 154 MB |
| **B:** opencv-headless 5.1.0 + the baseline | 285.5 MB | 108 | 101.4 MB | 101.3 MB | 0.72 s | 0.75 s | 189 MB |

- Cost of the runtime over the baseline: ORT adds **36.7 MB** folder and **13.7 MB** compressed; OpenCV adds **179 MB** and **63.6 MB** (its `cv2.abi3.so` is 80 MB, plus a second OpenBLAS at 38 MB and FFmpeg libraries such as `libavcodec` at 18 MB that a face helper never uses).
- Add the models: 38.9 MB raw, 36 MB compressed. A's `.tar.gz` of the whole extension is about 51.5 + 36 = **88 MB**; B's is about 101 + 36 = **137 MB**. The plan's "about 100 MB" holds for A, not for B.
- The 106 MB baseline is mostly `libpython3.12.so` (38 MB, from uv's unstripped CPython), numpy's OpenBLAS (23 MB, `libscipy_openblas64`), numpy (14 MB) and pi-heif's codecs (libavif, libheif, libde265, x265...). On Windows the Python runtime is smaller; **the baseline is where a build could shave** (drop numpy if only A's decode, unavoidable for A; B needs numpy too).
- Start times are for a helper that was just built (disk cache warm): "cold" here is the first run after the build, not a true cold cache, which I cannot clear without root. The antivirus and Windows start times need real Windows.

## 6. Recommendation

**Pipeline A, ONNX Runtime + NumPy, if size on disk and download matters; B, OpenCV, if embedding speed matters more and 137 MB is acceptable.** On the evidence:

| | A (ONNX Runtime + NumPy) | B (OpenCV headless) |
|---|---|---|
| Detections and embeddings | identical to B (IoU 1.000, cosine 0.9995 to 0.9999) | reference |
| Frozen helper (Linux) | 143 MB folder, 51.5 MB `.tar.gz` | 286 MB folder, 101 MB `.tar.gz` |
| Start | 0.56 s | 0.75 s |
| YuNet at 1,600 px, 1 thread | 152 ms | 244 ms |
| SFace per face, 1 thread | 51 ms | 30 ms |
| SFace per face, 7 threads | 23 ms | 10 ms |
| Code to write and keep | about 150 lines: priors/decode, NMS, Umeyama, affine with half-pixel fix, a patched YuNet | about 25 lines: two OpenCV calls |
| Model handling | patched YuNet file needed (fixed 640 input) | none |
| Extras to licence | onnxruntime (MIT) | opencv wheel bundles FFmpeg (LGPL) and other libraries: S3 must check |

Reasons for A: half the shipped size; detection is faster at the larger sizes; no FFmpeg or extra codecs in the helper (a smaller licence surface, which is S3's call); 0.2 s faster start. Cost: the YuNet shape patch, about 150 more lines, and SFace embedding about 1.7 to 2.4 times slower than OpenCV (23 to 51 ms against 10 to 30 ms per face). Embedding is roughly a third of per-photo time with 1 to 2 faces and dominates only in group photos, so the whole-pipeline difference is about 10 to 25% in A's disfavour for typical photos and larger for group photos.

Reasons for B: least code, faster embedding in every measurement. Cost: double the frozen size and more libraries to ship and to licence-check. B's detect is also slower at 1,600 and 2,048 (244 vs 152 ms and 330 vs 220 ms at 1 thread).

My pick is **A**: embedding speed can be recovered in the pipeline (worker processes, draft mode, a lower detection size for big photos), but 143 MB of extra download and install size cannot. If the lead values the 25-line implementation over 50 MB of download, B is a defensible answer, and the pipelines are interchangeable behind the helper protocol, since both produce the same faces and embeddings, so this decision can be revisited without touching the app or database.

### Effort of porting A into the helper

`spikes/faces/runtime/pipelines.py` is the starting point: `decode`, `nms`, `similarity_transform`, `align_pillow`, `PipelineA.detect/embed` are about 120 lines and are already tested against B. To port: (1) a build step that patches YuNet's declared shapes with `onnx` (or ship the patched file in `models/` with its own SHA-256 and say so in `LICENSES/`); (2) SFace's input is fixed at batch 1 in the zoo model, so embed in a loop; (3) normalised coordinates and 160 px face crops from the same decode; (4) a unit test with the cosine and IoU checks from `agree.py` against a stored few-face fixture, generated in code. About one day.

### Code reusable by phase 3

`decode` (draft mode, orientation, shrink), `similarity_transform` + `align_pillow` (exact), `PipelineA.detect` (priors, decode, NMS), `PipelineA.embed`, `agree.py` as a cross-check, `bench.py` for regression timing.

## 7. What Windows must still check

- Frozen size and `.zip` size of A (and B if still considered) with the Windows wheels; the Linux uv CPython `libpython` (38 MB) will not appear.
- Start time cold and warm, on a real disk with Defender real-time scanning on, for a `--onedir` helper with the CPU `onnxruntime` wheel (not the GPU or DirectML wheels, which add DLLs).
- Antivirus and SmartScreen reaction to the unsigned helper, and to a helper that was downloaded and extracted by the app.
- Speed on the author's Ryzen 3 5300U idle (this run was under load 6 to 12) and on Windows, with 7 worker processes at once and the memory they take.
- Whether `onnxruntime` 1.32 needs the Visual C++ runtime on a clean Windows (PyInstaller bundles `vcruntime140`, check it does).
- That the half-pixel alignment fix is still right: it depends only on Pillow, so it should be.

## 8. Open questions

- Detection size is not settled by this spike: faces over about 400 px vanish at 1,600 and up while small faces in groups need 1,600 to 2,048 (section 2, item 3). S4 should measure on real group photos and try a two-pass scheme (1,024, then a larger pass only when a photo looks like a group).
- Memory budget for 7 worker processes on 8 GB machines (section 4).
- ORT SFace speed: whether a re-exported SFace (constants folded, correct numerics) closes the gap with OpenCV is untested.
- opencv-headless 5.1.0 ships FFmpeg: S3 should check that if B stays a candidate. (The licences of the samples above are in section 1; none is committed.)

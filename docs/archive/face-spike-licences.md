# Face spike S3: licences (plan spike 5)

Date: 2026-11-28. Scope: can Imagory ship the YuNet + SFace models and the helper's Python stack
in an MIT app (the faces extension, a separate archive)? Sources are cited per claim. Anything not
confirmed is marked **UNCONFIRMED**. This is a technical licence review, not legal advice.

Wheel facts come from wheels downloaded and unpacked on 2026-11-28 (Linux x86_64, CPython 3.12):
onnxruntime 1.32.0, numpy 2.5.5, opencv-python-headless 5.1.0.95, Pillow 13.0.0, pi-heif 1.4.0
(all from PyPI). The Windows wheels were **not** inspected; they use the same build pipelines, but
re-check the file lists on Windows before release.

## Verdict table

| Item | Code / weights licence | Verdict | Note |
|---|---|---|---|
| YuNet weights (`face_detection_yunet_2023mar.onnx`, `..._2026may.onnx`) | MIT (c) 2020 Shiqi Yu | **OK with notices**, training-data risk is low-to-medium | Trained on WIDER FACE (inferred, see below), whose terms are not clearly permissive |
| SFace weights (`face_recognition_sface_2021dec.onnx`) | Apache-2.0 (zoo LICENSE has the unfilled template, no copyright holder) | **OK with notices**, training-data risk is **medium-high and unresolved** | Training set of the released weights is **UNCONFIRMED**; likely a research-only face set |
| AuraFace (later option) | Apache-2.0 (HF metadata) | **Not decided** | Training data is an undisclosed "commercial dataset"; see below |
| ONNX Runtime | MIT | OK with notices | Ship `LICENSE` and `ThirdPartyNotices.txt` |
| NumPy (+ OpenBLAS, LAPACK, libgfortran) | BSD-3-Clause; libgfortran is GPL-3.0-or-later WITH GCC-exception-3.1 | OK with notices | One `LICENSE.txt` in the wheel covers all of it |
| opencv-python-headless (+ FFmpeg and codecs) | MIT wrapper, OpenCV Apache-2.0, FFmpeg LGPL-2.1 | **OK with notices, but avoid if not needed** | Wheel's notice file misses the bundled OpenBLAS, libgfortran, libquadmath |
| Pillow | MIT-CMU, plus many bundled libraries (all permissive) | OK with notices | One `LICENSE` covers the bundled libs |
| pi-heif (libheif, libde265) | BSD-3 wrapper, **LGPL-3.0** libheif and libde265 | OK with notices (LGPL) | Dynamic `.so`/`.dll`, keep replaceable and offer source |
| PyInstaller (bootloader) | GPL-2.0 **with exception for frozen apps**; Apache-2.0 for a few files | OK, no notice required | Output may be shipped under any licence |

Blockers for MIT: **none found for code.** The only unresolved item is the training-data terms of
SFace (and, to a lesser degree, YuNet). Section "Training data" explains why this is a risk to
accept knowingly, not a technical blocker.

## YuNet

- Licence of the files in the zoo folder: README says "All files in this directory are licensed
  under MIT License"; the LICENSE file is MIT, "Copyright (c) 2020 Shiqi Yu".
  https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet and
  https://raw.githubusercontent.com/opencv/opencv_zoo/main/models/face_detection_yunet/LICENSE
- Hugging Face copy says the same (MIT, no structured licence metadata).
  https://huggingface.co/opencv/face_detection_yunet
- The 2026may file is a re-export of 2023mar with symbolic H/W dims, so it carries the same
  licence and training. https://raw.githubusercontent.com/opencv/opencv_zoo/main/models/face_detection_yunet/README.md
- Training code: BSD-3-Clause (repo badge). The repo names no licence for the released
  checkpoint and says nothing about commercial use.
  https://github.com/ShiqiYu/libfacedetection.train
- Training data: the zoo README names none and points to libfacedetection.train. That repo's
  instructions are "Download WIDER Face and place it under `data/widerface`" (labels from SCRFD),
  so the weights were trained on WIDER FACE. Whether the released checkpoint used only the train
  split is **UNCONFIRMED** (the zoo uses the validation split only for reported AP).
- Paper: Wu, Peng, Yu, "YuNet: A tiny millisecond-level face detector", Machine Intelligence
  Research 20(5), 2023 (citation in the zoo README).

## SFace

- Licence of the files in the zoo folder: "All files in this directory are licensed under
  Apache 2.0 License". The LICENSE file is the plain Apache-2.0 text with the appendix template
  left blank (`Copyright [yyyy] [name of copyright owner]`), so no holder is named.
  https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface and
  https://raw.githubusercontent.com/opencv/opencv_zoo/main/models/face_recognition_sface/LICENSE
- Zoo top-level README: "OpenCV Zoo is licensed under the Apache 2.0 license" and "Please refer
  to licenses of different models". https://github.com/opencv/opencv_zoo
- Upstream authors' repo (zhongyy/SFace) shows **no LICENSE file** and no usage restrictions, and
  does not say which dataset the released weights used. The Apache-2.0 grant therefore comes
  from the OpenCV zoo contributor, not demonstrably from the original authors. https://github.com/zhongyy/SFace
- Model card: "MobileFaceNet instances trained on the SFace loss function", ONNX converted by
  Chengrui Wang. It names no training data. https://huggingface.co/opencv/face_recognition_sface
- Paper (arXiv 2205.12010, SFace loss): experiments train on CASIA-WebFace (ResNet50), MS1MV2
  (ResNet100, 5.8M images) and VGGFace2 / MS-Celeb-1M variants. It does not mention MobileFaceNet
  (I searched the paper text). So **which dataset the shipped MobileFaceNet weights were trained
  on is UNCONFIRMED.** Every dataset in the paper is a web-scraped celebrity set. https://arxiv.org/abs/2205.12010

## Training-data terms (what they mean for an MIT app)

A model licence (MIT or Apache-2.0) does not by itself resolve the terms of the data the model
was trained on. Whether a restriction on a dataset carries through to a trained network is legally
unsettled, so treat each item below as a risk level, not a ruling.

| Dataset | Terms found | Evidence |
|---|---|---|
| WIDER FACE (YuNet) | Hugging Face mirror lists CC BY-NC-ND 4.0. I could not read the official page (its host failed TLS checks for the fetch tool), so the official terms are **UNCONFIRMED**. Images were collected from the public WIDER dataset (web search results) | https://huggingface.co/datasets/CUHK-CSE/wider_face , https://arxiv.org/abs/1511.06523 (paper page states no licence) |
| CASIA-WebFace | "Research and educational purposes", all rights reserved (second-hand copy of the CBSR page; original not retrieved) | Reposted at https://blog.csdn.net/Alpine_Climbing/article/details/50502492 ; paper https://arxiv.org/abs/1411.7923 |
| MS-Celeb-1M | Microsoft took the dataset down in June 2019; copies persist. Reports say images came from Creative Commons material, but I found no licence text and **no confirmed research-only wording** | https://www.vice.com/en/article/microsoft-deleted-a-facial-recognition-database-but-its-not-dead/ , https://betanews.com/2019/06/07/microsoft-deletes-ms-celeb-1m-database |
| MS1MV2 / VGGFace2 | Not checked beyond being named in the SFace paper. **UNCONFIRMED** | https://arxiv.org/abs/2205.12010 |

Plain assessment:

- **Nothing I found forbids redistributing the weights**, and nobody grants or denies a licence on
  the weights beyond the MIT and Apache-2.0 files above. The OpenCV zoo ships both models
  under those licences.
- **Risk is real but not a technical blocker.** Compare with the clearer case: InsightFace states
  that "the training data containing the annotation (and the models trained with these data) are
  available for non-commercial research purposes only", and that this applies to its downloaded
  models. That is exactly why the plan excludes `buffalo_*`. https://github.com/deepinsight/insightface/blob/master/README.md
  YuNet and SFace do not carry such a sentence, but their likely training sets are of the same
  kind (web-scraped, research-only).
- **Risk level, YuNet: low to medium.** It is a face detector (boxes), not a recogniser that
  encodes identities. WIDER FACE is a benchmark of web photos, and the likely NC-ND terms are
  about the dataset, not derivative networks.
- **Risk level, SFace: medium, unresolved.** It is an identity-embedding model, probably trained
  on a research-only celebrity set, and the exact set is unknown. Imagory is free, offline and MIT,
  which reduces commercial exposure but does not remove it.
- **Mitigations if the author wants to lower the risk:** (1) ask the zoo maintainers / SFace
  authors which data the shipped weights used (open an issue on opencv_zoo); (2) state in
  `LICENSES/` that the weights are third-party and that training-data terms are the model
  authors' responsibility; (3) keep models swappable, which the extension design already does;
  (4) keep the AuraFace tier optional and decide it separately.

## AuraFace (possible later model)

- Hugging Face model card: "License: apache-2.0" in metadata; no link to a licence text, and no
  statement on whether it covers the weights. https://huggingface.co/fal/AuraFace-v1
- Training data: "AuraFace was trained on a commercial dataset comprising face images from
  various sources." No dataset is named, so its provenance and terms cannot be checked.
  Same page. Embedding size and file size are not stated there (the plan's "about 250 MB"
  remains unconfirmed).
- Verdict: do not commit to it yet. A published Apache-2.0 claim with undisclosed training data is
  no better than SFace's position, and arguably less checkable. Recheck before offering it.

## Runtime libraries

### ONNX Runtime 1.32.0 (MIT)
- PyPI metadata: MIT. https://pypi.org/pypi/onnxruntime/json
- Wheel contains `onnxruntime/LICENSE` (1 KB) and `onnxruntime/ThirdPartyNotices.txt` (335 KB),
  which includes Apache-2.0, BSD, and one MPL-2.0 text (I saw "MPL v2.0, Mozilla Public License
  Version 2.0" in it; MPL is file-level copyleft and fine unmodified). No GPL text found by
  `grep`. Bundled binaries: `libonnxruntime.so.1.32.0`, `libonnxruntime_providers_shared.so`.
- Archive must carry: `LICENSE` and `ThirdPartyNotices.txt`.

### NumPy 2.5.5
- Wheel `numpy-*.dist-info/licenses/LICENSE.txt` (46 KB) lists NumPy BSD-3 plus bundled
  OpenBLAS (BSD-3-Clause), LAPACK (BSD-3-Clause-Open-MPI) and "GCC runtime library libgfortran"
  (GPL-3.0-or-later WITH GCC-exception-3.1), statically linked into `numpy.libs/libscipy_openblas64_*.so`.
  The GCC Runtime Library Exception allows shipping this in non-GPL programs. Small extra
  licence files exist (`numpy/random/LICENSE.md`, `numpy/ma/LICENSE`, libdivide, highway,
  dragon4 under `dist-info/licenses/numpy/...`).
- Archive must carry: the wheel's `LICENSE.txt` as is (it already contains the bundled-library
  sections).

### opencv-python-headless 5.1.0.95
- `cv2/LICENSE.txt` is MIT, "Copyright (c) Olli-Pekka Heinisuo" (the packaging).
  `cv2/LICENSE-3RD-PARTY.txt` (181 KB) states OpenCV is Apache-2.0 and covers libpng, libjpeg-turbo,
  libvpx (BSD-3), dav1d (BSD-2), FFmpeg (**LGPL-2.1**), and others.
- The Linux wheel bundles `libavcodec`, `libavformat`, `libavutil`, `libswscale`, `libswresample`
  (FFmpeg), libaom, libavif, libdav1d, libvpx, libpng, plus **libopenblasp, libgfortran and
  libquadmath**. The listed codec libraries are all BSD or LGPL, so I found no GPL-only FFmpeg
  build in the file list (I did not run `ffmpeg -L`; the FFmpeg GPL/LGPL build flag is therefore
  **UNCONFIRMED** at binary level, but the shipped notice says LGPL-2.1).
- **Notice gap:** `LICENSE-3RD-PARTY.txt` has no entries for OpenBLAS, libgfortran or libquadmath
  (grep count 0), although the wheel bundles them. libquadmath is normally LGPL-2.1+ and libgfortran
  GPL-3 with the GCC exception. If opencv is shipped, add those notices ourselves (the NumPy
  `LICENSE.txt` already has OpenBLAS and libgfortran text).
- Recommendation: if the helper uses the `onnxruntime` + NumPy + Pillow path for YuNet and
  SFace (their pre/post-processing is simple), **drop OpenCV entirely**. That removes FFmpeg,
  its LGPL obligations, about 80 MB of `cv2` and the notice gap. (S1 decides the runtime; this is
  only the licence view.)
- Windows wheel not inspected. FFmpeg LGPL relinking: ship FFmpeg as separate shared libraries
  (the wheel already does) and don't statically bundle it in the PyInstaller binary.

### Pillow 13.0.0 (MIT-CMU)
- Wheel `licenses/LICENSE` (70 KB): "licensed under the open source MIT-CMU License", and it
  appends the licences of bundled libraries (AOM, Brotli, dav1d, FreeType (FTL), HarfBuzz, LCMS2,
  libavif, libjpeg-turbo, libtiff, libwebp, libpng, openjpeg, XZ, zstd, libxcb ...). The Linux
  wheel bundles those as `pillow.libs/*.so`.
- Archive must carry: that `LICENSE` as is. Note FreeType's FTL requires an acknowledgement
  that the software is "based in part on the work of the FreeType Team"; the bundled text includes
  it. Do not strip it. (If Pillow is built without freetype for the helper, less to carry.)

### pi-heif 1.4.0 (libheif, libde265)
- `licenses/LICENSE.txt`: BSD-3-Clause for the wrapper ("Copyright (c) 2021-2023, Pillow-Heif
  contributors").
- `licenses/LICENSES_bundled.txt` verbatim: "License for 'pi-heif' binary wheels: LGPLv3, due to
  base library licenses", listing **libheif (LGPLv3)** and **libde265 (LGPLv3)** with source links.
  Notice staleness: it says libheif v1.18.1 and libde265 v1.0.15 while the bundled files are
  `libheif.so.1.23.0` and `libde265.so.0.2.0`, so copy the notice and also record the real
  versions and source links in our own `LICENSES/`.
- LGPL-3.0 is allowed by the project rule. Obligations: ship the licence text and the source or a
  written offer for the exact versions, keep the libraries as separate dynamic files in the
  `--onedir` bundle so users can replace them (do not merge them into a one-file blob).
  An app that only dynamically links is not itself put under LGPL.
- HEIC patent note: libde265 / HEVC decoding may carry patent royalty claims in some regions; this
  is outside copyright licences and was not researched. **UNCONFIRMED / flag to author.**
  (Imagory already reads HEIC in the main app through the same stack, so the exposure is not new.)

### PyInstaller bootloader
- Dual-licensed: GPL-2.0 with an exception for building commercial products, Apache-2.0 for a few
  files. "The executable bundles generated by PyInstaller from your source code can be shipped
  with whatever license you want", and "You do not need to include PyInstaller's license file
  with your application." https://pyinstaller.org/en/stable/license.html
- Verdict: OK, no notice required. Optional courtesy: list it in `THIRD_PARTY_LICENSES.txt`.

## Files `LICENSES/` must hold (in the faces archive)

One text file per bundled component, copied from the packages themselves:

1. `imagory-LICENSE.txt` (Imagory MIT)
2. `yunet-MIT.txt` (zoo `face_detection_yunet/LICENSE`, "Copyright (c) 2020 Shiqi Yu") plus a
   provenance line: source URL, file name, SHA-256
3. `sface-Apache-2.0.txt` (zoo `face_recognition_sface/LICENSE`), plus a provenance line citing the
   SFace paper and https://github.com/zhongyy/SFace, and the statement that the training data of the
   weights is not documented by the zoo
4. `onnxruntime-LICENSE.txt` and `onnxruntime-ThirdPartyNotices.txt`
5. `numpy-LICENSE.txt` (the wheel's `LICENSE.txt`, includes OpenBLAS, LAPACK, libgfortran + GCC
   exception)
6. `pillow-LICENSE.txt` (the wheel's `LICENSE`, includes all bundled libraries)
7. `pi-heif-LICENSE.txt` and `pi-heif-LICENSES_bundled.txt`, plus `libheif-LGPL-3.0.txt`,
   `libde265-LGPL-3.0.txt` and a note giving the **actual** bundled versions and the upstream
   source URLs (https://github.com/strukturag/libheif, https://github.com/strukturag/libde265)
8. Only if OpenCV ships: `opencv-python-LICENSE.txt`, `opencv-python-LICENSE-3RD-PARTY.txt`
   (Apache-2.0, FFmpeg LGPL-2.1, libvpx, dav1d and more), and added notices for OpenBLAS (BSD-3),
   libgfortran (GPL-3 + GCC exception) and libquadmath (LGPL-2.1+), which the wheel omits
9. `python-LICENSE.txt` (PSF licence of the Python runtime frozen by PyInstaller) and licences of
   any other pure-Python dependency the helper adds (not inspected here)
10. `THIRD_PARTY_LICENSES.txt`: index listing each component, version, licence and URL (also
    surfaced in the install confirmation dialog per the plan)

The helper's pip-installed dist-info `licenses/` folders are a good machine source; the build
script should collect them rather than hand-copy.

## Findings for the author (decisions to confirm)

1. **Ship YuNet + SFace as planned**: code licences are fine for an MIT app. The model files are
   provided under MIT and Apache-2.0 by the OpenCV zoo.
2. **Accept the training-data risk explicitly**, especially for SFace, or first ask opencv_zoo / the
   SFace authors which dataset the released MobileFaceNet used. This is the one item I could not
   close.
3. **Prefer ONNX Runtime + NumPy + Pillow over OpenCV** in the helper, if S1 agrees, to drop FFmpeg
   and the opencv notice gap.
4. **Keep pi-heif's LGPL libraries as separate dynamic files** and ship source links and versions.
5. The plan's "about 250 MB" figure for AuraFace and its embedding size remain unverified.

## Gaps not closed

- Official WIDER FACE terms (the homepage failed TLS validation in the fetch tool).
- Original CASIA-WebFace download agreement (only a repost seen).
- Which dataset the zoo's SFace MobileFaceNet weights used.
- Windows wheel contents and the PyInstaller-frozen file list.
- FFmpeg binary build flags in the opencv wheel.

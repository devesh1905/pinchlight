# What Pinchlight uses from others

| What | By | Licence | Where |
| --- | --- | --- | --- |
| Hand and face landmark models | Google, MediaPipe | [Apache 2.0](licenses/Apache-2.0.txt) | `pinchlight/models` |
| Icons in the bar and the settings | Phosphor Icons | [MIT](licenses/Phosphor-MIT.txt) | `pinchlight/icons.py` |
| Inter Tight, the typeface of the website | The Inter Project Authors | [OFL 1.1](licenses/InterTight-OFL.txt) | `docs/fonts` |
| Space pictures in the film | ESA/Webb, NASA and CSA | [CC BY 4.0](https://esawebb.org/copyright/) | `docs/img` |
| The lake behind the windows | Kathrine Coonjohn | [Unsplash License](https://unsplash.com/license) | `docs/img/lake.webp` |

## Changes to the models

The files in `pinchlight/models` were converted by `tools/convert.py` from TensorFlow Lite to ONNX. The sources:

| File | Bytes | SHA-256 |
| --- | --- | --- |
| [face_landmarker.task](https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task) | 3,758,596 | `64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff` |
| [hand_landmarker.task](https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task) | 7,819,105 | `fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1` |

## In the setup program

The setup program also carries these, unchanged, with their licences in the folder `licences` beside the program:

| What | Licence | Source |
| --- | --- | --- |
| Python 3.13, with Tcl/Tk | [PSF](https://docs.python.org/3/license.html) | [python.org](https://www.python.org) |
| numpy | BSD | [numpy.org](https://numpy.org) |
| Pillow | MIT-CMU | [python-pillow.org](https://python-pillow.org) |
| ONNX Runtime | MIT | [onnxruntime.ai](https://onnxruntime.ai) |
| PyAV | BSD | [github.com/PyAV-Org/PyAV](https://github.com/PyAV-Org/PyAV) |
| FFmpeg and the libraries PyAV brings, x264 and x265 among them | LGPL and [GPL](licenses/GPL-3.0.txt) | [the sources and how they are built](https://github.com/PyAV-Org/pyav-ffmpeg) |

These libraries are separate files that you may replace. Pinchlight's own code stays under MIT.

## Not included

BullsEye (Bigspin AI, MIT) and PyTorch are needed only for eyes and hand, and you install them yourself. Without the setup program, `pip` installs the packages above under their own licences.

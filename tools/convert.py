"""Turns Google's landmark models (.task, Apache 2.0) into .onnx files, so that Google's own program is not needed:
that one reports usage to play.googleapis.com and has no switch for it. Runs once, offline.

The results are already in pinchlight/models; this is only how they were made. Needs the `onnx` and `flatbuffers` packages, the two
.task files (addresses in THIRD_PARTY.md) in a folder, and schema_py_generated.py from the mediapipe package (mediapipe/tasks/metadata).

  python tools/convert.py <folder> <schema_py_generated.py>
"""
import importlib.util
import sys
import zipfile
from pathlib import Path

import numpy as np
import onnx
from onnx import TensorProto as TP, helper as h, numpy_helper as nh

WANT = {"face_landmarker.task": {"face_detector.tflite": "face_find", "face_landmarks_detector.tflite": "face_points",
                                 "face_blendshapes.tflite": "face_look", "geometry_pipeline_metadata_landmarks.binarypb": None},
        "hand_landmarker.task": {"hand_detector.tflite": "hand_find", "hand_landmarks_detector.tflite": "hand_points"}}


def load_schema(path):
    s = importlib.util.spec_from_file_location("schema", path)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


def convert(data, S, name):
    m = S.ModelT.InitFromObj(S.Model.GetRootAs(data, 0))
    g = m.subgraphs[0]
    ops = {v: k for k, v in vars(S.BuiltinOperator).items() if isinstance(v, int)}
    typ = {S.TensorType.FLOAT32: np.float32, S.TensorType.FLOAT16: np.float16, S.TensorType.INT32: np.int32}
    nodes, inits, const, n = [], [], {}, [0]
    shape = lambda i: [int(x) for x in (g.tensors[i].shape if g.tensors[i].shape is not None else [])]
    for i, t in enumerate(g.tensors):
        b = m.buffers[t.buffer].data
        if b is not None and len(b):
            const[i] = np.frombuffer(bytes(b), typ[t.type]).reshape(shape(i))

    def new(tag="t"):
        n[0] += 1
        return f"{tag}_{n[0]}"

    def put(a):
        k = new("c")
        inits.append(nh.from_array(np.ascontiguousarray(a), k))
        return k

    def node(op, ins, out=None, **at):
        out = out or new()
        nodes.append(h.make_node(op, ins, [out], **at))
        return out

    names = {}

    def ref(i):
        if i not in names:
            a = const[i]
            names[i] = put(a.astype(np.float32) if a.dtype == np.float16 else a.astype(np.int64) if a.dtype == np.int32 else a)
        return names[i]

    ACT = S.ActivationFunctionType

    def finish(o, x, act):
        if act == ACT.RELU:
            x = node("Relu", [x])
        elif act == ACT.RELU6:
            x = node("Clip", [x, put(np.float32(0)), put(np.float32(6))])
        elif act != ACT.NONE:
            raise ValueError(f"activation {act}")
        names[o] = x

    def pads(size, k, stride, dil, kind):
        if kind == S.Padding.VALID:
            return [0, 0, 0, 0]
        lo, hi = [], []
        for s, kk, st, d in zip(size, k, stride, dil):
            p = max(0, (-(-s // st) - 1) * st + (kk - 1) * d + 1 - s)
            lo.append(p // 2); hi.append(p - p // 2)
        return lo + hi

    nchw = lambda x: node("Transpose", [x], perm=[0, 3, 1, 2])
    nhwc = lambda x: node("Transpose", [x], perm=[0, 2, 3, 1])
    for i in g.inputs:
        names[i] = "in"
    for op in g.operators:
        c = m.operatorCodes[op.opcodeIndex]
        kind = ops[max(c.builtinCode, c.deprecatedBuiltinCode)]
        a, i, o = op.builtinOptions, [int(x) for x in op.inputs], int(op.outputs[0])
        if kind == "DEQUANTIZE":
            const[o] = const[i[0]].astype(np.float32)
        elif kind in ("CONV_2D", "DEPTHWISE_CONV_2D"):
            k, size = const[i[1]], shape(i[0])[1:3]
            st, dil = [a.strideH, a.strideW], [a.dilationHFactor, a.dilationWFactor]
            group = 1
            if kind == "CONV_2D":
                w = k.transpose(0, 3, 1, 2)
            else:
                group = shape(i[0])[3]
                w = k.transpose(3, 0, 1, 2)
            ins = [nchw(ref(i[0])), put(w.astype(np.float32))] + ([ref(i[2])] if len(i) > 2 and i[2] >= 0 else [])
            x = node("Conv", ins, strides=st, dilations=dil, group=group, kernel_shape=list(w.shape[2:]), pads=pads(size, w.shape[2:], st, dil, a.padding))
            finish(o, nhwc(x), a.fusedActivationFunction)
        elif kind == "MAX_POOL_2D":
            k, st = [a.filterHeight, a.filterWidth], [a.strideH, a.strideW]
            x = node("MaxPool", [nchw(ref(i[0]))], kernel_shape=k, strides=st, pads=pads(shape(i[0])[1:3], k, st, [1, 1], a.padding))
            finish(o, nhwc(x), a.fusedActivationFunction)
        elif kind == "FULLY_CONNECTED":
            w = const[i[1]]
            x = node("Reshape", [ref(i[0]), put(np.array([-1, w.shape[1]], np.int64))])
            ins = [x, ref(i[1])] + ([ref(i[2])] if len(i) > 2 and i[2] >= 0 else [])
            finish(o, node("Gemm", ins, transB=1), a.fusedActivationFunction)
        elif kind in ("ADD", "SUB", "MUL", "DIV"):
            finish(o, node(kind.capitalize(), [ref(i[0]), ref(i[1])]), a.fusedActivationFunction)
        elif kind == "SQUARED_DIFFERENCE":
            d = node("Sub", [ref(i[0]), ref(i[1])])
            names[o] = node("Mul", [d, d])
        elif kind == "RSQRT":
            names[o] = node("Reciprocal", [node("Sqrt", [ref(i[0])])])
        elif kind in ("RELU", "LOGISTIC", "NEG", "SQRT"):
            names[o] = node({"RELU": "Relu", "LOGISTIC": "Sigmoid", "NEG": "Neg", "SQRT": "Sqrt"}[kind], [ref(i[0])])
        elif kind == "PRELU":
            names[o] = node("PRelu", [ref(i[0]), ref(i[1])])
        elif kind == "PAD":
            names[o] = node("Pad", [ref(i[0]), put(const[i[1]].T.reshape(-1).astype(np.int64))])
        elif kind == "RESHAPE":
            names[o] = node("Reshape", [ref(i[0]), put(np.array(shape(o), np.int64))])
        elif kind == "TRANSPOSE":
            names[o] = node("Transpose", [ref(i[0])], perm=[int(x) for x in const[i[1]]])
        elif kind == "CONCATENATION":
            finish(o, node("Concat", [ref(x) for x in i], axis=a.axis), a.fusedActivationFunction)
        elif kind == "MEAN":
            names[o] = node("ReduceMean", [ref(i[0]), put(const[i[1]].reshape(-1).astype(np.int64))], keepdims=int(a.keepDims))
        elif kind == "SUM":
            names[o] = node("ReduceSum", [ref(i[0]), put(const[i[1]].reshape(-1).astype(np.int64))], keepdims=int(a.keepDims))
        elif kind == "STRIDED_SLICE":
            r = len(shape(i[0]))
            b, e, s = (const[x].reshape(-1).astype(np.int64) for x in i[1:4])
            if a.ellipsisMask or a.newAxisMask:
                raise ValueError("slice")
            b = np.array([0 if a.beginMask >> q & 1 else b[q] for q in range(len(b))], np.int64)
            e = np.array([2 ** 31 if a.endMask >> q & 1 or a.shrinkAxisMask >> q & 1 and e[q] == 0 else e[q] for q in range(len(e))], np.int64)
            x = node("Slice", [ref(i[0]), put(b), put(e), put(np.arange(len(b), dtype=np.int64)), put(s)])
            names[o] = node("Reshape", [x, put(np.array(shape(o), np.int64))])
        elif kind == "RESIZE_BILINEAR":
            mode = "half_pixel" if a.halfPixelCenters else "align_corners" if a.alignCorners else "asymmetric"
            size = np.array([shape(i[0])[0], shape(i[0])[3], *shape(o)[1:3]], np.int64)
            names[o] = nhwc(node("Resize", [nchw(ref(i[0])), "", "", put(size)], mode="linear", coordinate_transformation_mode=mode))
        else:
            raise ValueError(kind)
    outs = []
    for q, o in enumerate(g.outputs):
        node("Identity", [names[int(o)]], f"out{q}")
        outs.append(h.make_tensor_value_info(f"out{q}", TP.FLOAT, shape(o)))
    graph = h.make_graph(nodes, name, [h.make_tensor_value_info("in", TP.FLOAT, shape(g.inputs[0]))], outs, inits)
    model = h.make_model(graph, opset_imports=[h.make_opsetid("", 18)], producer_name="pinchlight")
    model.ir_version = 9
    onnx.checker.check_model(model)
    return model


if __name__ == "__main__":
    MODELS, S = Path(sys.argv[1]), load_schema(sys.argv[2])
    for task, files in WANT.items():
        z = zipfile.ZipFile(MODELS / task)
        for f, out in files.items():
            if out is None:
                (MODELS / "face_shape.bin").write_bytes(z.read(f))
                continue
            model = convert(z.read(f), S, out)
            onnx.save(model, str(MODELS / f"{out}.onnx"))
            print(out, len(model.graph.node), "steps", (MODELS / f"{out}.onnx").stat().st_size, "bytes")

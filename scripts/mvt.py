"""Minimal Mapbox Vector Tile (MVT 2.1) reader, standard library only.

It decodes just enough of the protobuf encoding to check layer names,
feature counts, property keys and value types, feature IDs and geometry
types. It doesn't decode geometry coordinates.
"""

import gzip
import struct

GEOM_TYPES = {0: "Unknown", 1: "Point", 2: "LineString", 3: "Polygon"}

GZIP_MAGIC = b"\x1f\x8b"


def is_gzip(data):
    return data[:2] == GZIP_MAGIC


def maybe_gunzip(data):
    return gzip.decompress(data) if is_gzip(data) else data


def _varint(buf, pos):
    result = 0
    shift = 0
    while True:
        b = buf[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if not b & 0x80:
            return result, pos
        shift += 7
        if shift > 63:
            raise ValueError("varint too long")


def _fields(buf):
    """Yield (field_number, wire_type, value) for one protobuf message."""
    pos = 0
    end = len(buf)
    while pos < end:
        key, pos = _varint(buf, pos)
        field, wire = key >> 3, key & 7
        if wire == 0:
            value, pos = _varint(buf, pos)
        elif wire == 1:
            value = buf[pos : pos + 8]
            pos += 8
        elif wire == 2:
            length, pos = _varint(buf, pos)
            value = buf[pos : pos + length]
            pos += length
        elif wire == 5:
            value = buf[pos : pos + 4]
            pos += 4
        else:
            raise ValueError("unsupported wire type %d" % wire)
        if pos > end:
            raise ValueError("truncated message")
        yield field, wire, value


def _packed_varints(buf):
    pos = 0
    out = []
    while pos < len(buf):
        v, pos = _varint(buf, pos)
        out.append(v)
    return out


def _zigzag(n):
    return (n >> 1) ^ -(n & 1)


def _value(buf):
    for field, _wire, v in _fields(buf):
        if field == 1:
            return "String", v.decode("utf-8")
        if field == 2:
            return "Float", struct.unpack("<f", v)[0]
        if field == 3:
            return "Double", struct.unpack("<d", v)[0]
        if field == 4:
            return "Int", v - (1 << 64) if v >= 1 << 63 else v
        if field == 5:
            return "UInt", v
        if field == 6:
            return "SInt", _zigzag(v)
        if field == 7:
            return "Bool", bool(v)
    return "Empty", None


def decode(data):
    """Decode an (optionally gzipped) MVT into a list of layer dicts.

    Each layer is {"name", "version", "extent", "features": [
        {"id": int|None, "type": str, "properties": {key: (type, value)}}
    ]}.
    """
    data = maybe_gunzip(data)
    layers = []
    for field, wire, layer_buf in _fields(data):
        if field != 3 or wire != 2:
            continue
        name = None
        version = 1
        extent = 4096
        keys = []
        values = []
        raw_features = []
        for lf, _lw, lv in _fields(layer_buf):
            if lf == 1:
                name = lv.decode("utf-8")
            elif lf == 15:
                version = lv
            elif lf == 5:
                extent = lv
            elif lf == 3:
                keys.append(lv.decode("utf-8"))
            elif lf == 4:
                values.append(_value(lv))
            elif lf == 2:
                raw_features.append(lv)
        features = []
        for fbuf in raw_features:
            fid = None
            gtype = 0
            tags = []
            for ff, _fw, fv in _fields(fbuf):
                if ff == 1:
                    fid = fv
                elif ff == 2:
                    tags = _packed_varints(fv)
                elif ff == 3:
                    gtype = fv
            props = {}
            for i in range(0, len(tags) - 1, 2):
                props[keys[tags[i]]] = values[tags[i + 1]]
            features.append(
                {
                    "id": fid,
                    "type": GEOM_TYPES.get(gtype, str(gtype)),
                    "properties": props,
                }
            )
        layers.append(
            {
                "name": name,
                "version": version,
                "extent": extent,
                "features": features,
            }
        )
    return layers

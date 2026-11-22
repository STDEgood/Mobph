"""把 PNG 打包成 Windows ICO（内嵌 PNG 格式）。"""
import struct
import sys
from pathlib import Path


def png_to_ico(png_path: str, ico_path: str):
    png_data = Path(png_path).read_bytes()
    if png_data[:8] != b'\x89PNG\r\n\x1a\n':
        raise ValueError(f'不是合法的 PNG: {png_path}')

    width = struct.unpack('>I', png_data[16:20])[0]
    height = struct.unpack('>I', png_data[20:24])[0]

    # ICO header: reserved(2) + type(2, =1) + count(2)
    header = struct.pack('<HHH', 0, 1, 1)

    # ICONDIRENTRY: 16 bytes
    w_byte = 0 if width >= 256 else width
    h_byte = 0 if height >= 256 else height
    entry = struct.pack(
        '<BBBBHHII',
        w_byte, h_byte, 0, 0, 1, 32,
        len(png_data), 6 + 16,
    )

    Path(ico_path).write_bytes(header + entry + png_data)
    print(f'ICO: {ico_path} ({len(header) + len(entry) + len(png_data)} bytes)')


if __name__ == '__main__':
    png_to_ico(sys.argv[1], sys.argv[2])
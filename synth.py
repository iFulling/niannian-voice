# 系统之声 —— sherpa-onnx 本地神经 TTS 合成 CLI（一次性生成 wav，用于测试/离线导出）
# 主程序不再调它（改为 tts.py 里模型常驻）；建模逻辑与 tts.py 共用 load_local_tts。
#
# 用法：
#   python synth.py --dir voices/vits-melo-tts-zh_en --text "你好" --out out.wav [--speed 1.0] [--sid 0]

import argparse
import os
import sys
import wave
import struct

from tts import load_local_tts


def write_wav(path, samples, sample_rate):
    """把 float 采样（-1~1）转成 16-bit PCM 写成 wav，只用标准库，不依赖 soundfile。"""
    frames = bytearray()
    for s in samples:
        # 裁剪到 [-1, 1] 再放大到 int16，防止溢出爆音
        if s > 1.0:
            s = 1.0
        elif s < -1.0:
            s = -1.0
        frames += struct.pack("<h", int(s * 32767))
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)      # 16-bit
        w.setframerate(sample_rate)
        w.writeframes(bytes(frames))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True, help="音色目录（含 model.onnx / tokens.txt 等）")
    ap.add_argument("--text", required=True)
    ap.add_argument("--out", required=True, help="输出 wav 路径")
    ap.add_argument("--speed", type=float, default=1.0, help="语速倍率，>1 更快")
    ap.add_argument("--sid", type=int, default=0, help="说话人 id（多说话人模型才有意义）")
    args = ap.parse_args()

    try:
        tts = load_local_tts(args.dir)
    except Exception as e:
        print(str(e), file=sys.stderr)
        sys.exit(2)

    audio = tts.generate(args.text, sid=args.sid, speed=args.speed)
    if not audio or len(audio.samples) == 0:
        print("合成结果为空", file=sys.stderr)
        sys.exit(4)

    write_wav(args.out, audio.samples, audio.sample_rate)


if __name__ == "__main__":
    main()

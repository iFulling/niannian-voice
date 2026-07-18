# 系统之声 —— CosyVoice3 本地神经音色引擎（zero-shot 声音克隆）
#
# 与 tts.py 里的 LocalEngine（sherpa-onnx）接口对齐：name() / speak(text) / stop()，
# 复用同一套分句、峰值归一化、sounddevice 串行播放框架，只把「合成内核」换成 CosyVoice3。
#
# 为什么单独成文件：CosyVoice3 的依赖（torch/transformers/整个 cosyvoice 包）又重又慢，
# import 一次就要拉起 2GB 权重。放进 tts.py 顶部会拖垮「只跑过滤/只用 SAPI」的场景。
# tts.py 只在 cfg["engine"]=="cosyvoice" 时才 import 本模块，重依赖全延迟到那一刻。
#
# 硬约束：必须在 CosyVoice3 那套 .venv 里跑（该 venv 用 --system-site-packages，
# 是系统 python 的超集，sherpa/pywin32/sounddevice 也都在，主程序可整体在此 venv 内跑）。

import os
import re
import sys
import time

# 必须先 import torch，再 import onnxruntime。torch 的 __init__ 会调
# os.add_dll_directory 注册它自带的 CUDA 12.8/cuDNN 9 运行时目录，
# 之后 onnxruntime-gpu 的 onnxruntime_providers_cuda.dll 才能通过间接依赖
# 找到 cudnn64_9.dll / cublas64_12.dll / cudart64_12.dll 等。
# 顺序反了就是 "LoadLibrary failed with error 126" → CUDAExecutionProvider 不可用，
# onnx 部分整体回落 CPU。cosyvoice 内部也 import torch，但这里显式提前一次，
# 防止未来有人在启动早期先 import sherpa_onnx/其它 ort 消费者打破顺序。
import torch  # noqa: F401  # 触发 CUDA dll 目录注册，onnxruntime-gpu 依赖此

# CosyVoice 仓库根目录：本文件同级的 CosyVoice/
_HERE = os.path.dirname(os.path.abspath(__file__))
_COSY_ROOT = os.path.join(_HERE, "CosyVoice")

# 分句：CosyVoice3 的 LLM 能吃整段中文，但太长会「合成塌陷/超时」，且长段合成
# 期间无法及时响应打断（barge-in）。按标点切成短句、逐句合成播放，既让打断跟手，
# 又避免超长句翻车。切句时标点被剥掉，正是塌陷的常见触发点，一并规避。
_CLAUSE_SPLIT = re.compile(r"[，。！？；、,.!?;\n]+")
# 至少含一个中文字或拉丁字母才值得送去合成；纯数字/符号碎片没有可念内容，跳过。
# （注：CosyVoice3 自带文本规整，含字的句子里的数字能正常读，这里只挡「纯符号」整句。）
_VOICEABLE = re.compile(r"[一-鿿a-zA-Z]")


def _ensure_sys_path():
    """把 CosyVoice 仓库根和它的 Matcha-TTS 子模块加进 sys.path。

    官方 example.py 第一行就是 sys.path.append('third_party/Matcha-TTS')——
    cosyvoice 包内部 import matcha.* 依赖它。仓库根本身也要在 path 上，
    这样 `import cosyvoice.cli.cosyvoice` 才找得到。
    """
    matcha = os.path.join(_COSY_ROOT, "third_party", "Matcha-TTS")
    for p in (_COSY_ROOT, matcha):
        if p not in sys.path:
            sys.path.insert(0, p)


class CosyVoiceEngine:
    """CosyVoice3-0.5B 本地神经音色，zero-shot 声音克隆。模型在 __init__ 加载一次并常驻。

    zero-shot 机制：给一段参考音频（prompt_wav）+ 它对应的文本（prompt_text），
    模型就用那个嗓子念你要合成的文本。参考音频决定音色，可换成任意人声。

    合成走 GPU（RTF≈0.71，比实时快）。加载慢（首次约 33s，之后约 10s，权重被 OS 缓存），
    所以务必单例常驻，别每句重建。
    """

    def __init__(self, cfg, fallback=None):
        import numpy as np
        import sounddevice as sd

        self._np = np
        self._sd = sd
        self.fallback = fallback

        # 参考音频与参考文本：决定克隆出来的音色。默认用仓库自带的 zero_shot_prompt.wav。
        # 想换自己的嗓子：把 wav 路径和它准确的转写文本填进 config。
        prompt_wav = cfg.get("cosyPromptWav") or os.path.join(_COSY_ROOT, "asset", "zero_shot_prompt.wav")
        if not os.path.isabs(prompt_wav):
            prompt_wav = os.path.join(_HERE, prompt_wav)
        self._prompt_wav = prompt_wav
        # CosyVoice3 的参考文本习惯带一段 system prompt 前缀（见官方 example.py）。
        self._prompt_text = cfg.get("cosyPromptText") or \
            "You are a helpful assistant.<|endofprompt|>希望你以后能够做的比我还好呦。"

        if not os.path.isfile(self._prompt_wav):
            raise FileNotFoundError(f"参考音频不存在: {self._prompt_wav}")

        # 模型目录：默认 CosyVoice/pretrained_models/Fun-CosyVoice3-0.5B
        model_dir = cfg.get("cosyModelDir") or os.path.join(_COSY_ROOT, "pretrained_models", "Fun-CosyVoice3-0.5B")
        if not os.path.isabs(model_dir):
            model_dir = os.path.join(_HERE, model_dir)
        if not os.path.isdir(model_dir):
            raise FileNotFoundError(f"CosyVoice3 模型目录不存在: {model_dir}")

        _ensure_sys_path()
        # cosyvoice 内部有些相对路径假设（如 wetext 资源），切到仓库根最稳妥。
        _cwd = os.getcwd()
        try:
            os.chdir(_COSY_ROOT)
            from cosyvoice.cli.cosyvoice import AutoModel
            t0 = time.time()
            self._model = AutoModel(model_dir=model_dir)
            self._load_secs = time.time() - t0
        finally:
            os.chdir(_cwd)

        self.sr = self._model.sample_rate
        # 逐句峰值归一化目标（与 LocalEngine 同义）：None/0 关闭。
        self._norm_peak = cfg.get("normalizePeak") or 0.0
        self._stop_flag = False

    def name(self):
        return "CosyVoice3 本地神经音色（zero-shot 克隆）"

    def _synth(self, text):
        """合成一句，返回 float32 numpy 一维采样（可能为空）。全程在仓库根 cwd 下跑。"""
        np = self._np
        _cwd = os.getcwd()
        try:
            os.chdir(_COSY_ROOT)
            chunks = []
            for j in self._model.inference_zero_shot(
                text, self._prompt_text, self._prompt_wav, stream=False
            ):
                # tts_speech 是 torch tensor，形状 (1, samples)。转成一维 numpy。
                s = j["tts_speech"].squeeze(0).cpu().numpy().astype(np.float32)
                chunks.append(s)
        finally:
            os.chdir(_cwd)
        if not chunks:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(chunks)

    def _norm(self, samples):
        """峰值归一化：把偏轻的整体抬到目标峰值，gain 封顶 6x 防噪声爆音。"""
        np = self._np
        if self._norm_peak <= 0:
            return samples
        peak = float(np.max(np.abs(samples)))
        if peak > 1e-4:
            gain = min(self._norm_peak / peak, 6.0)
            if gain > 1.0:
                samples = samples * gain
        return samples

    def speak(self, text):
        np = self._np
        self._stop_flag = False
        if not text or not text.strip():
            return
        # 按标点分句，逐句合成播放：打断跟手、避免超长句翻车。纯符号碎片跳过。
        clauses = [c for c in _CLAUSE_SPLIT.split(text) if c.strip() and _VOICEABLE.search(c)]
        if not clauses:  # 整行没有可念内容（全数字/符号），跳过
            return
        tail = np.zeros(int(self.sr * 0.4), dtype=np.float32)  # 尾部静音，防尾巴被切
        sep = np.zeros(int(self.sr * 0.12), dtype=np.float32)  # 句间短停顿
        spoke_any = False
        for idx, c in enumerate(clauses):
            if self._stop_flag:  # 被打断，停止后续句子
                return
            try:
                samples = self._synth(c)
            except Exception as e:
                # 某句合成失败：有兜底就整行回落（不半句 CosyVoice 半句 SAPI），绝不丢话。
                if self.fallback is not None and not spoke_any:
                    print(f"[系统之声] CosyVoice3 合成异常（{e}），本行改用 " + self.fallback.name(), file=sys.stderr)
                    self.fallback.speak(text)
                    return
                continue  # 已经念了一部分，跳过这句坏的，继续念后面
            if len(samples) == 0:
                continue
            samples = self._norm(samples)
            if self._stop_flag:  # 合成期间被打断，别再播这句
                return
            last = (idx == len(clauses) - 1)
            play = np.concatenate([samples, tail if last else sep])
            self._sd.play(play, self.sr)
            self._sd.wait()  # 同步等播完，保证串行
            spoke_any = True
        # 整行都没念出来（全部合成为空），且有兜底 → 回落，绝不丢话
        if not spoke_any and self.fallback is not None:
            self.fallback.speak(text)

    def stop(self):
        """打断当前播放（barge-in）。合成中的句子靠 _stop_flag 拦下不播。"""
        self._stop_flag = True
        try:
            self._sd.stop()
        except Exception:
            pass

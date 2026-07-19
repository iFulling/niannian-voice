# 系统之声 —— CosyVoice3 本地神经音色引擎（zero-shot 声音克隆）
#
# 与 tts.py 里的 LocalEngine（sherpa-onnx）接口对齐：name() / speak(text) / stop()，
# 复用同一套分句、峰值归一化、sounddevice 串行播放框架，只把「合成内核」换成 CosyVoice3。
#
# 为什么单独成文件：CosyVoice3 的依赖（torch/transformers/整个 cosyvoice 包）又重又慢，
# import 一次就要拉起 2GB 权重。放进 tts.py 顶部会拖垮「只跑过滤/只用 SAPI」的场景。
# tts.py 只在 cfg["engine"]=="cosyvoice" 时才 import 本模块，重依赖全延迟到那一刻。
#
# 依赖装在系统 Python 3.11.9（C:\Users\iFulling\.pyenv\pyenv-win\versions\3.11.9）里，
# 直接 `python system_voice.py` 就能跑，不需要 venv。CosyVoice3 依赖与 sherpa/pywin32/
# sounddevice 共处一个解释器；重依赖靠 tts.py 里的 lazy import 拖到用时才加载。

import os
import re
import sys
import time

# ── OpenMP 冲突预防：必须在 import torch 之前 ────────────────────────────
# 本机 PATH 上挂着一份旧版 Intel libiomp5md.dll（OpenMP 运行时），位于
# C:\Program Files (x86)\Common Files\Intel\Shared Libraries\redist\intel64\compiler，
# 是 2015 年的老版本。torch 的 c10.dll / torch_cpu.dll / shm.dll 都依赖 libiomp5md.dll；
# 一旦这份 2015 版先于 torch 自带的那份进入进程，OpenMP 运行时版本不匹配，torch 的
# DLL 初始化例程就会失败——症状是 `[WinError 1114] c10.dll 初始化例程失败`
# （或 `[WinError 127] shm.dll ... 找不到指定的程序`），整块 CosyVoice 静默回落 SAPI。
# 单独 `import torch` 时因 torch\lib 同目录优先命中自带版而正常，只有在真实终端环境里
# （PATH 顺序/其它模块触发）才踩到 Intel 那份，故表现为「命令行必挂、隔离环境却正常」。
#
# 修复：在 import torch 前，抢先把 torch 自带的正确版 libiomp5md.dll 载入内存。Windows 的
# DLL 加载器让 torch 的 c10.dll 绑定到先入内存、且与它同目录的这份，Intel 老版再被加载也
# 不会顶替，冲突消除。用 find_spec 定位（不触发 import torch）。找不到就静默跳过，不致命。
# KMP_DUPLICATE_LIB_OK=TRUE 作双保险：万一两份 OpenMP 仍同时驻留，避免 "OMP: Error #15" 硬中止。
if sys.platform == "win32":
    os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
    try:
        import ctypes
        import importlib.util
        _spec = importlib.util.find_spec("torch")
        if _spec and _spec.submodule_search_locations:
            _omp = os.path.join(list(_spec.submodule_search_locations)[0], "lib", "libiomp5md.dll")
            if os.path.isfile(_omp):
                ctypes.WinDLL(_omp)  # 抢占：让正确版先入进程模块表
    except Exception:
        pass  # 预加载失败不致命，交给下面的 import torch 走正常流程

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
# 英文句点 . 只在「非小数」处才当分句符：夹在数字之间的点（0.6、3.14、RTF 0.49）用前后向
# 断言 (?<!\d)\.|\.(?!\d) 保护不切——否则「0.6」会被切成「0」「6」两句、小数点丢失，
# 念出来成了「零 六」而不是「零点六」。其余中/英标点照旧切。
_CLAUSE_SPLIT = re.compile(r"(?:[，。！？；、,!?;\n]|(?<!\d)\.|\.(?!\d))+")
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

        # 语气指令（instruct 模式）：非空则合成走 inference_instruct2，用自然语言控制语气/情感/
        # 语速，音色仍由 prompt_wav 决定；留空则退回纯 zero-shot 克隆。前缀/结尾引导自动补。
        _instruct = (cfg.get("cosyInstruct") or "").strip()
        self._instruct_text = ("You are a helpful assistant. " + _instruct + "<|endofprompt|>") if _instruct else ""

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

        # 换 RL 强化版 LLM：CosyVoice3 默认加载 base 的 llm.pt，但目录里还躺着 RL 后训练的
        # llm.rl.pt（官方评测错字更少、更稳）。model.load 就是分别 load_state_dict，这里只把
        # llm 的权重单独换成 RL 版，flow/hift 一点不动，加载多花约 1~2s。失败（文件缺/结构
        # 不符）则维持 base，不致命。
        self._used_rl = False
        if cfg.get("cosyUseRL"):
            _rl = os.path.join(model_dir, "llm.rl.pt")
            if os.path.isfile(_rl):
                try:
                    m = self._model.model
                    m.llm.load_state_dict(
                        torch.load(_rl, map_location=m.device, weights_only=True), strict=True
                    )
                    m.llm.to(m.device).eval()
                    self._used_rl = True
                except Exception as e:
                    print(f"[系统之声] RL 版 LLM 加载失败（{e}），维持 base 版", file=sys.stderr)

        self.sr = self._model.sample_rate
        # 逐句峰值归一化目标（与 LocalEngine 同义）：None/0 关闭。
        self._norm_peak = cfg.get("normalizePeak") or 0.0
        self._min_clause = int(cfg.get("cosyMinClause") or 0)  # 分句后合并过短句的目标字数
        self._stop_flag = False

        # 预热：第一句合成要现编译 CUDA kernel（实测冷启第一句干等 ~11-13s，冷启 RTF≈3.8）。
        # 加载阶段先拿一句废话跑一遍，把这次编译开销挪进「模型加载中」这段用户本就在等的时间里；
        # 之后第一句真正的话就跟稳态一样快（RTF≈0.5，秒出），「叮」不再卡十几秒。预热失败不致命。
        self._warm_secs = 0.0
        try:
            _tw = time.time()
            self._synth("你好。")
            self._warm_secs = time.time() - _tw
        except Exception:
            pass

        # 预合成固定开头并缓存：beepType="voice" 时，「叮」和固定前缀（prefix，如「宿主，」）
        # 每次都一样，加载阶段一起合成成「叮，宿主」存住；之后每条消息即时播放这段缓存
        # （零合成延迟），正文首句可在这更长的固定开头播放期间同步合成，掩盖更多首句合成时间，
        # 「宿主」也零延迟、且和「叮」连贯不再单独蹦。Speaker 端据 handles_voice_beep 跳过拼
        # 字符串；正文里的 prefix 由 speak() 剥掉避免重复。预合成失败不致命。
        self._prefix = cfg.get("prefix") or ""
        self._beep_audio = None
        self._beep_absorbs_prefix = False
        if cfg.get("beep") and (cfg.get("beepType") or "voice") == "voice":
            word = cfg.get("beepWord") or "叮"
            _pfx = self._prefix.strip().rstrip("，、,")  # 前缀去尾标点，拼成「叮，宿主」
            lead = (word + "，" + _pfx) if _pfx else word
            try:
                a = self._synth(lead)
                if len(a):
                    gap = np.zeros(int(self.sr * 0.15), dtype=np.float32)  # 末尾一小段停顿，模拟逗号
                    self._beep_audio = np.concatenate([self._norm(a), gap])
                    self._beep_absorbs_prefix = bool(_pfx)
            except Exception:
                self._beep_audio = None
        self.handles_voice_beep = self._beep_audio is not None

    def name(self):
        return "CosyVoice3 本地神经音色（zero-shot 克隆）"

    def _synth(self, text):
        """合成一句，返回 float32 numpy 一维采样（可能为空）。全程在仓库根 cwd 下跑。"""
        np = self._np
        _cwd = os.getcwd()
        try:
            os.chdir(_COSY_ROOT)
            # 有语气指令走 instruct2（音色仍来自 prompt_wav，指令控语气/情感/语速）；
            # 否则纯 zero-shot 克隆（音色和语气都随参考音频）。
            if self._instruct_text:
                gen = self._model.inference_instruct2(
                    text, self._instruct_text, self._prompt_wav, stream=False
                )
            else:
                gen = self._model.inference_zero_shot(
                    text, self._prompt_text, self._prompt_wav, stream=False
                )
            chunks = []
            for j in gen:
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

    def _merge_short(self, clauses):
        """把过短的相邻句合并到至少 _min_clause 字再合成。CosyVoice 对两三字的短句容易吞字/
        冒杂音/音色飘（短句是不稳定重灾区），并成有上下文的句子明显更稳。代价是打断粒度变粗
        （合并的几句一起念、一起被打断）。_min_clause<=0 或只有一句时不合并。"""
        n = self._min_clause
        if n <= 0 or len(clauses) <= 1:
            return clauses
        out, buf = [], ""
        for c in clauses:
            buf = (buf + "，" + c) if buf else c
            if len(buf) >= n:
                out.append(buf)
                buf = ""
        if buf:  # 收尾残余并进最后一句，避免尾巴又是个孤零短句
            if out:
                out[-1] = out[-1] + "，" + buf
            else:
                out.append(buf)
        return out

    def speak(self, text):
        np = self._np
        self._stop_flag = False
        if not text or not text.strip():
            return
        # 固定前缀（如「宿主，」）已并入即时播放的「叮，宿主」缓存，这里从正文剥掉避免重复念。
        if self._beep_absorbs_prefix and self._prefix and text.startswith(self._prefix):
            text = text[len(self._prefix):]
        # 按标点分句，逐句合成播放：打断跟手、避免超长句翻车。纯符号碎片跳过。
        clauses = [c for c in _CLAUSE_SPLIT.split(text) if c.strip() and _VOICEABLE.search(c)]
        if not clauses:  # 整行没有可念内容（全数字/符号），跳过
            return
        clauses = self._merge_short(clauses)  # 合并过短句，减少短句合成不稳
        tail = np.zeros(int(self.sr * 0.4), dtype=np.float32)  # 尾部静音，防尾巴被切
        sep = np.zeros(int(self.sr * 0.12), dtype=np.float32)  # 句间短停顿

        def _synth_safe(clause):
            """合成一句并归一化；失败返回 Exception 对象（供上层决定是否回落），空返回空数组。"""
            try:
                s = self._synth(clause)
                return self._norm(s) if len(s) else s
            except Exception as e:
                return e

        spoke_any = False
        # 即时播放预合成的人声「叮」（零合成延迟），在它响着的 ~0.6s 里同步合成正文首句，
        # 用「叮」的时长掩盖首句合成——叮播完正好接上首句，感知上不再有「读完才开口」的静默。
        beep_playing = False
        if self._beep_audio is not None and not self._stop_flag:
            self._sd.play(self._beep_audio, self.sr)
            beep_playing = True
        # 合成/播放流水线：先合成第 0 句，之后「发当前句去播放（非阻塞）→ 趁播放期间合成下一句
        # → 等当前句播完」。稳态 RTF<1，合成通常比播放快，下一句在当前句播放时就备好了，
        # 墙钟时间从「音频总长×(1+RTF)」压到「≈音频总长」，句间也不再有合成造成的停顿。
        pending = _synth_safe(clauses[0])   # 叮响着的同时合成首句（重叠）
        if beep_playing and not self._stop_flag:
            self._sd.wait()                 # 等叮播完，再串行接正文
        for idx in range(len(clauses)):
            if self._stop_flag:  # 被打断，停止后续句子
                return
            cur = pending
            if isinstance(cur, Exception):
                # 某句合成失败：有兜底且还没出过声就整行回落（不半句 Cosy 半句 SAPI），绝不丢话。
                if self.fallback is not None and not spoke_any:
                    print(f"[系统之声] CosyVoice3 合成异常（{cur}），本行改用 " + self.fallback.name(), file=sys.stderr)
                    self.fallback.speak(text)
                    return
                cur = np.zeros(0, dtype=np.float32)  # 已念过一部分：跳过这句坏的，继续后面
            last = (idx == len(clauses) - 1)
            # 先把当前句发出去（sd.play 非阻塞，后台播放），播放期间去合成下一句
            playing = False
            if len(cur) > 0 and not self._stop_flag:
                self._sd.play(np.concatenate([cur, tail if last else sep]), self.sr)
                playing = True
            if not last:
                pending = _synth_safe(clauses[idx + 1])  # 藏进当前句的播放时长里
            if playing:
                self._sd.wait()  # 等当前句播完，保证串行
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

"""日本語の文を強気/弱気に点数化する共通部品（東証版。2026-12-21）。
- 向き：jarvisx17/japanese-sentiment-analysis（有価証券報告書の文章 chABSA で学習した金融向け。肯定/否定の2択）
- 中立の度合い：christian-phu/bert-finetuned-japanese-sentiment の「中立」の確率
score = (P肯定 − P否定) × (1 − P中立)   …（−1〜+1）。「株主総会を開催」のような中立の文が弱気に寄らないように弱める。
8つの見本で、向きは8つとも正しく、中立の文は −0.11 程度になることを確認（2026-12-21）。
どちらも無料（Hugging Face）。初回だけモデルを取得し、以後は ~/.cache/huggingface の保存分を使う。
"""
import torch
from transformers import AutoTokenizer, AutoModelForSequenceClassification

DIR_M = "jarvisx17/japanese-sentiment-analysis"
NEU_M = "christian-phu/bert-finetuned-japanese-sentiment"
_dev = "mps" if torch.backends.mps.is_available() else "cpu"
_m = {}


def _load(name):
    if name not in _m:
        tok = AutoTokenizer.from_pretrained(name)
        mdl = AutoModelForSequenceClassification.from_pretrained(name).to(_dev).eval()
        lab = {i: l.lower() for i, l in mdl.config.id2label.items()}
        _m[name] = (tok, mdl, lab)
    return _m[name]


@torch.no_grad()
def _probs(name, texts, batch, max_len):
    tok, mdl, lab = _load(name)
    out = []
    for i in range(0, len(texts), batch):
        enc = tok(texts[i:i + batch], padding=True, truncation=True, max_length=max_len, return_tensors="pt").to(_dev)
        out += torch.softmax(mdl(**enc).logits, -1).cpu().tolist()
    return out, lab


def score(texts, batch=64, max_len=96):
    """texts のリスト → [(score, 'pos'/'neg'/'neu'), ...]（米国版 sent_model.score と同じ形）"""
    if not texts:
        return []
    pd_, ld = _probs(DIR_M, texts, batch, max_len)
    pn_, ln = _probs(NEU_M, texts, batch, max_len)
    ip = [i for i, l in ld.items() if l.startswith("pos")][0]; ineg = [i for i, l in ld.items() if l.startswith("neg")][0]
    iu = [i for i, l in ln.items() if l.startswith("neu")][0]
    res = []
    for a, b in zip(pd_, pn_):
        s = (a[ip] - a[ineg]) * (1 - b[iu])
        res.append((round(s, 3), "pos" if s >= 0.3 else "neg" if s <= -0.3 else "neu"))
    return res


if __name__ == "__main__":
    import time
    T = ["トヨタ、営業利益が過去最高を更新 通期予想を上方修正", "ソニーG株が急落、ゲーム事業の減益を嫌気", "任天堂、株主総会を開催",
         "日経平均、反落 米金利上昇で利益確定売り", "キーエンス、増配を発表 株価は年初来高値", "○○社、業績予想を下方修正 最終赤字に転落",
         "当期は原材料価格の高騰により減益となりました", "売上高は前年同期比12.3%増の1,234億円となりました"]
    for t, s in zip(T, score(T)): print(s, t)
    t0 = time.time(); score(T * 75); print(f"600件 {time.time()-t0:.1f}s on {_dev}")

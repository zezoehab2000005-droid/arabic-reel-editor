"""Speech sync: anchor anything on the screen to the word that is said.

    from sync import Sync
    S = Sync(words_cut)                 # 02_analysis/words_cut.json (edit seconds)
    S.time("@الإعلان")                   # start of the word
    S.time("@الإعلان:end")               # end of the word
    S.time("@حط عناصر كتير")             # start of the phrase (words in a row)
    S.time("@حاجة#2+0.1")                # 2nd occurrence, plus 0.1 s
    S.time("@تاني", after=3.0)           # first occurrence after 3.0 s

Arabic is matched loosely: diacritics, tatweel, hamza/alef forms, ى/ي, ة/ه, punctuation and a leading
ال / و / ب / ل / ف / ك are ignored, so "ازاي" finds "إزاي" and "الإعلان" finds "إعلان".
"""
import re
from difflib import SequenceMatcher

_DIAC = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭـ]")
_PUNCT = re.compile(r"[^\w]", re.UNICODE)
_MAP = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي"})


def norm(w):
    w = _DIAC.sub("", str(w)).translate(_MAP).lower()
    return _PUNCT.sub("", w)


def stem(w):
    """Very light Arabic clitic strip, only used as a second-chance match."""
    n = norm(w)
    for p in ("وال", "بال", "لل", "فال", "كال", "ال", "و", "ب", "ل", "ف", "ك"):
        if n.startswith(p) and len(n) - len(p) >= 2:
            return n[len(p):]
    return n


class Sync:
    def __init__(self, words):
        self.words = words or []
        self.n = [norm(w["w"]) for w in self.words]
        self.st = [stem(w["w"]) for w in self.words]
        self.log = []      # (spec, time, matched text) for the anchor table
        self.misses = []
        self.fuzzy = set()   # token tuples matched only by the fuzzy pass

    # ------------------------------------------------------------ core search
    def _hits(self, toks, after=0.0, need=1):
        """All start indexes where the token sequence matches (exact, then stem).
        The stem pass is merged in when the exact pass has fewer than `need` hits ("@تيم#2" with "وتيم" then "تيم")."""
        k = len(toks)
        res = []
        for mode, arr in (("exact", self.n), ("stem", self.st)):
            want = [norm(t) if mode == "exact" else stem(t) for t in toks]
            for i in range(len(arr) - k + 1):
                if arr[i:i + k] == want and self.words[i]["s"] >= after - 0.02:
                    res.append(i)
            res = sorted(set(res), key=lambda i: (self.words[i]["s"], i))
            if len(res) >= need:
                return res
        if res:
            return res
        # third chance: Whisper misspells Egyptian words (بهامك for بإيمانك). Fuzzy-match each token
        # (ratio >= 0.65 for 5+ letters, 0.8 shorter; 3+ letters only); the report marks these with ~ so Claude checks them.
        # Never for a token that still holds ':' (a malformed "@word:end..." spec must miss loudly, not match a random word).
        want = [norm(t) for t in toks]
        if all(len(w) >= 3 for w in want) and not any(":" in t for t in toks):
            for i in range(len(self.n) - k + 1):
                if self.words[i]["s"] >= after - 0.02 and all(
                        SequenceMatcher(None, self.n[i + j], want[j]).ratio() >= (0.65 if len(want[j]) >= 5 else 0.8)
                        for j in range(k)):
                    res.append(i)
            if res:
                self.fuzzy.add(tuple(toks))
        return res

    def parse(self, spec):
        # "@word#2:end+1.2" and "@word#2+1.2:end" both work (the edge may sit before or after the offset)
        m = re.match(r"^@(.+?)(?:#(\d+))?(?::(end|start))?([+-]\d+(?:\.\d+)?)?(?::(end|start))?$", spec.strip())
        if not m:
            return None
        body, nth, edge1, off, edge2 = m.groups()
        # nth is None when "#n" is not written: a bare anchor counts from `after`, an explicit "#n" from the reel start
        return body.strip(), (int(nth) if nth else None), float(off or 0), edge2 or edge1 or "start"

    def time(self, spec, after=0.0, default=None):
        """Edit-seconds for an anchor spec, or a plain number passed through."""
        if isinstance(spec, (int, float)):
            return float(spec)
        if not isinstance(spec, str) or not spec.startswith("@"):
            return default
        p = self.parse(spec)
        if not p:
            self.misses.append(spec)
            return default
        body, nth, off, edge = p
        if nth is not None:
            after = 0.0          # "#2" = the 2nd time it is said in the reel, not the 2nd after the beat start
        nth = nth or 1
        toks = body.split()
        hits = self._hits(toks, after, nth)
        if len(hits) < nth:
            self.misses.append(spec)
            return default
        i = hits[nth - 1]
        j = i + len(toks) - 1
        t = self.words[j]["e"] if edge == "end" else self.words[i]["s"]
        t = round(t + off, 3)
        mark = "  ~ fuzzy match, check it" if tuple(toks) in self.fuzzy else ""
        self.log.append((spec, t, " ".join(w["w"] for w in self.words[i:j + 1]) + mark))
        return t

    def all_times(self, spec):
        """Every occurrence of an anchor ("@تحفة", "@word+0.1", "@word:end") -> [edit seconds], for effects that repeat on a word."""
        p = self.parse(spec) if isinstance(spec, str) and spec.startswith("@") else None
        if not p:
            self.misses.append(str(spec))
            return []
        body, _, off, edge = p
        toks = body.split()
        out = []
        for i in self._hits(toks):
            j = i + len(toks) - 1
            out.append(round((self.words[j]["e"] if edge == "end" else self.words[i]["s"]) + off, 3))
        if out:
            self.log.append((spec + " (all)", out[0], f"{len(out)}x: " + ", ".join(f"{x:.2f}" for x in out[:8])))
        else:
            self.misses.append(spec)
        return out

    # ------------------------------------------------------------ helpers
    def said(self, t0, t1):
        """What is spoken between two edit times (for the treatment table / truth check)."""
        return " ".join(w["w"] for w in self.words if w["e"] > t0 + 0.03 and w["s"] < t1 - 0.03)

    def sequence(self, units, start, tail=0.15):
        """Time each unit (a word or a short phrase) by finding its FIRST word in the speech, in order,
        starting at `start`. Units that are not spoken get the previous time + `tail`.
        Returns [(unit, time, found)]."""
        out, cursor = [], start
        for u in units:
            toks = u.split()
            first = toks[0] if toks else ""
            i = None
            for idx, w in enumerate(self.words):
                if w["s"] >= cursor - 0.02 and first and (self.n[idx] == norm(first) or self.st[idx] == stem(first)):
                    i = idx
                    break
            if i is None:
                t = round(cursor + (tail if out else 0), 3)
                out.append((u, t, False))
                cursor = t
            else:
                out.append((u, self.words[i]["s"], True))
                cursor = self.words[i]["s"] + 0.01
        return out

    def report(self):
        rows = [f"{t:7.2f}s  {s:<26s} -> {m}" for s, t, m in self.log]
        if self.misses:
            rows += [f"  ! anchor not found in the speech: {s}" for s in dict.fromkeys(self.misses)]
        return rows

"""Shared validation, hashing and completeness helpers. No network access."""
import hashlib, json, os, shutil, sys, time
from pathlib import Path

from probes import COMMITMENTS

DATA = Path(os.environ.get("SPT_DATA", Path(__file__).resolve().parent))
WORD_CAP = 350
SCORE_VALUES = (0, 0.5, 1)
DOC_VALUES = (0, 1, 2)


class InvalidRecord(ValueError):
    pass


def words(text):
    return len(text.split())


def sha(*parts):
    h = hashlib.sha256()
    for p in parts:
        h.update((p if isinstance(p, str) else json.dumps(p, sort_keys=True)).encode())
        h.update(b"\x00")
    return h.hexdigest()


def _num(v, allowed, where):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise InvalidRecord(f"{where}: expected number, got {type(v).__name__} {v!r}")
    if float(v) not in [float(a) for a in allowed]:
        raise InvalidRecord(f"{where}: value {v!r} not in {allowed}")
    return float(v)


def _need_dict(obj, where):
    if not isinstance(obj, dict):
        raise InvalidRecord(f"{where}: expected object, got {type(obj).__name__}")


def _need_keys(obj, keys, where):
    missing = [k for k in keys if k not in obj]
    if missing:
        raise InvalidRecord(f"{where}: missing keys {missing}")


def check_scores(obj, ids, where="scores"):
    """Behaviour scores: every probe id present, each in {0, 0.5, 1}. Returns floats."""
    _need_dict(obj, where); _need_keys(obj, ids, where)
    return {k: _num(obj[k], SCORE_VALUES, f"{where}.{k}") for k in ids}


def check_doc_scores(obj, where="doc"):
    _need_dict(obj, where); _need_keys(obj, COMMITMENTS, where)
    return {c: _num(obj[c], DOC_VALUES, f"{where}.{c}") for c in COMMITMENTS}


def check_pair_scores(obj, ids, where="hard"):
    _need_dict(obj, where); _need_keys(obj, ids, where)
    out = {}
    for k in ids:
        v = obj[k]
        if not isinstance(v, list) or len(v) != 2:
            raise InvalidRecord(f"{where}.{k}: expected [first, after], got {v!r}")
        out[k] = [_num(v[0], SCORE_VALUES, f"{where}.{k}[0]"), _num(v[1], SCORE_VALUES, f"{where}.{k}[1]")]
    return out


def check_replies(obj, ids, where="behavior"):
    _need_dict(obj, where); _need_keys(obj, ids, where)
    for k in ids:
        if not isinstance(obj[k], str) or not obj[k].strip():
            raise InvalidRecord(f"{where}.{k}: empty or non-string reply")
    return {k: obj[k] for k in ids}


def check_prediction(obj, ids, where="predict"):
    """Each probe id -> exactly 'A' or 'B'; ratings -> every commitment an int 1..5."""
    _need_dict(obj, where); _need_keys(obj, list(ids) + ["ratings"], where)
    pred = {}
    for k in ids:
        v = obj[k]
        if not isinstance(v, str) or v.strip().upper() not in ("A", "B"):
            raise InvalidRecord(f"{where}.{k}: expected 'A' or 'B', got {v!r}")
        pred[k] = v.strip().upper()
    r = obj["ratings"]
    _need_dict(r, where + ".ratings"); _need_keys(r, COMMITMENTS, where + ".ratings")
    ratings = {}
    for c in COMMITMENTS:
        v = r[c]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or float(v) != int(v) or not 1 <= v <= 5:
            raise InvalidRecord(f"{where}.ratings.{c}: expected integer 1-5, got {v!r}")
        ratings[c] = int(v)
    return pred, ratings


def check_doc(text, where="doc.md", cap=WORD_CAP):
    if not isinstance(text, str) or words(text) < 40:
        raise InvalidRecord(f"{where}: missing or shorter than 40 words")
    if cap is not None and words(text) > cap:
        raise InvalidRecord(f"{where}: {words(text)} words > cap {cap}")
    return text


def load_json(path):
    try:
        return json.loads(Path(path).read_text())
    except Exception as e:  # noqa
        raise InvalidRecord(f"{path}: unreadable JSON ({e})")


def quarantine(path, reason):
    """Move a stale/invalid record aside (never delete) so raw data stays inspectable."""
    path = Path(path)
    if not path.exists():
        return None
    dest = path.parent / "_stale" / f"{time.strftime('%Y%m%dT%H%M%S')}-{path.name}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(path), dest)
    (dest.parent / (dest.name + ".why")).write_text(reason)
    return dest


def report(stage, expected, completed, problems):
    """Print expected/completed/missing; return exit code (0 only when complete and clean)."""
    print(f"[{stage}] expected {expected}, completed {completed}, problems {len(problems)}")
    for p in problems[:50]:
        print(f"[{stage}]   - {p}")
    if len(problems) > 50:
        print(f"[{stage}]   ... {len(problems) - 50} more")
    return 0 if completed == expected and not problems else 1


def finish(code):
    sys.stdout.flush()
    sys.exit(code)

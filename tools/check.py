"""현장 후기 초안 검사. 인터넷과 AI를 쓰지 않고, 파이썬만 있으면 된다.

  python tools/check.py draft  <작업 폴더>   원고 검사
  python tools/check.py review <작업 폴더>   검수 기록까지 검사

작업 폴더: brief.json, photos/, draft.md, review.md
끝난 값: 0 통과, 1 고칠 것 있음
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PRIVATE = {
    "전화번호": r"(?:\+?82[-\s.]?)?0?1[016789][-\s.]?\d{3,4}[-\s.]?\d{4}(?!\d)|(?<!\d)0\d{1,2}[-\s.)]{1,2}\d{3,4}[-\s.]\d{4}(?!\d)",
    "전자우편이나 주소": r"[\w.+-]+@[\w-]+\.[\w.]+|https?://\S+",
    "출입번호": r"(?:공동\s*현관|현관|비밀\s*번호|비번)[^\n,.]{0,12}?[*#]?\d{3,}",
    "차량번호": r"(?<!\d)\d{2,3}\s?[가-힣]\s?\d{4}(?!\d)",
    "동·호수": r"\d{2,4}\s*동\s*-?\s*\d{2,4}\s*호?|(?<!\d)\d{3,4}\s*동(?![가-힣])|(?<!\d)\d{3,4}\s*호(?!스)|(?<![\w-])\d{3}\s*-\s*\d{3,4}(?![\w-])",
    "금액": r"(?<!\d)\d[\d,]*(?:\.\d+)?\s*(?:(?:천|백|십)?\s*만\s*)?원(?![가-힣]*(?:형|목))",
}


class Stop(Exception):
    """사람이 읽을 이유와 함께 멈춘다."""


def load(path):
    if not path.is_file():
        raise Stop(f"{path.name} 파일이 없습니다.")
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError:
        raise Stop(f"{path.name} 을 읽을 수 없습니다. 쉼표나 따옴표를 확인하세요.") from None


def private_marks(text, phone):
    text = text.replace(phone, "") if phone else text
    return [f"{name}: {m.group(0).strip()}" for name, rx in PRIVATE.items() for m in re.finditer(rx, text)]


def parse(md):
    md = "\n" + md.replace("\r", "").lstrip("\ufeff")
    parts = {}
    for name in ("제목", "본문", "해시태그"):
        if md.count(f"\n# {name}\n") != 1:
            raise Stop(f"원고에 '# {name}' 구역이 정확히 1개 있어야 합니다.")
        parts[name] = md.split(f"\n# {name}\n")[1].split("\n# ")[0].strip()
    return parts


def photos_in(body):
    """[(표시, 파일, 설명)]"""
    return [(m[1], m[2].partition("|")[0].strip(), m[2].partition("|")[2].strip())
            for m in re.finditer(r"^\[(사진|대표사진)\][ \t]*(.*)$", body, re.M)]


def check_draft(job, config):
    """(고칠 것, 주의, 원고) 를 돌려준다."""
    brief = load(job / "brief.json")
    if brief.get("consent") is not True:
        raise Stop("손님의 공개 동의(consent)가 없습니다. 동의를 받은 작업만 글로 씁니다.")
    path = job / "draft.md"
    if not path.is_file():
        raise Stop("draft.md 파일이 없습니다.")
    text = path.read_text(encoding="utf-8")
    d, bad, warn = parse(text), [], []
    source = json.dumps(brief, ensure_ascii=False)
    phone = config.get("phone", "")

    if not d["제목"] or "\n" in d["제목"]:
        bad.append("제목은 한 줄이어야 합니다.")
    for line in d["본문"].split("\n"):
        if re.match(r"^\[(사진|대표사진|인용)\]", line):
            continue
        if line.strip().startswith("["):
            bad.append(f"모르는 표시: {line[:40]}")
        elif len(line) > 45:
            warn.append(f"긴 줄: {line[:30]}…")

    used = photos_in(d["본문"])
    names, known = [n for _, n, _ in used], {p["file"] for p in brief.get("photos", [])}
    if sum(kind == "대표사진" for kind, _, _ in used) != 1:
        bad.append("[대표사진] 은 정확히 1장이어야 합니다.")
    if len(set(names)) != len(names):
        bad.append("같은 사진을 두 번 썼습니다.")
    if len(names) < config.get("min_photos", 5):
        bad.append(f"사진이 {len(names)}장뿐입니다. 최소 {config.get('min_photos', 5)}장이 필요합니다.")
    for name, caption in {n: c for _, n, c in used}.items():
        if name not in known:
            bad.append(f"기록에 없는 사진: {name}")
        elif not (job / "photos" / name).is_file():
            bad.append(f"사진 파일 없음: {name}")
        if not caption:
            bad.append(f"사진 설명이 비었습니다: {name}")
    quotes = re.findall(r"^\[인용\][ \t]*(.*)$", d["본문"], re.M)
    if phone and (len(quotes) != 1 or phone not in quotes[0]):
        bad.append(f"[인용] 에 문의전화 {phone} 이 1개 있어야 합니다.")
    if config.get("greeting") and config["greeting"] not in d["본문"]:
        bad.append("config.json 의 인사말이 본문에 없습니다.")

    tags, need = d["해시태그"].split(), config.get("required_tags", [])
    if [t for t in need if t not in tags]:
        bad.append("꼭 넣을 해시태그가 빠졌습니다: " + " ".join(t for t in need if t not in tags))
    if len(tags) > config.get("max_tags", 30) or len(set(tags)) != len(tags) or not all(re.fullmatch(r"#[\w가-힣]+", t) for t in tags):
        bad.append(f"해시태그는 중복 없이 {config.get('max_tags', 30)}개 이내여야 합니다.")

    bad += ["개인정보나 금액으로 보입니다. " + x for x in private_marks(text, phone)]
    bad += [f"쓰지 않기로 한 말: {w}" for w in config.get("avoid_words", []) if w in text]
    flat = lambda s: re.sub(r"[\s-]", "", s).upper()
    for m in sorted(set(re.findall(r"[A-Z]{2,}-?[A-Z]*\d{2,}[A-Z]*", text))):
        if flat(m) not in flat(source):
            bad.append(f"기록에 없는 모델명: {m}")
    for y in sorted(set(re.findall(r"(?:19|20)\d\d년", text))):
        if y not in source:
            bad.append(f"근거 없는 연도: {y}")
    for m in sorted(set(re.findall(r"\d+(?:\.\d+)?\s*(?:cm|mm|센티|밀리)", text, re.I))):
        if flat(m) not in flat(source):
            warn.append(f"기록에 없는 치수: {m}. 사진에서 직접 읽었는지 확인하세요.")
    return bad, warn, d


def check_review(job, body):
    path = job / "review.md"
    if not path.is_file():
        return ["review.md 파일이 없습니다."]
    text = path.read_text(encoding="utf-8")
    bad = [f"사진 대조 기록 없음: {n}" for _, n, _ in photos_in(body) if not re.search(rf"^-\s*{re.escape(n)}:\s*\S", text, re.M)]
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    if not lines or not re.fullmatch(r"판정:\s*통과", lines[-1]):
        bad.append("마지막 줄이 '판정: 통과' 가 아닙니다.")
    return bad


def main(argv):
    if len(argv) != 2 or argv[0] not in ("draft", "review"):
        print(__doc__)
        return 1
    job = Path(argv[1])
    try:
        config = load(ROOT / "config.json")
        bad, warn, d = check_draft(job, config)
        if argv[0] == "review":
            bad += check_review(job, d["본문"])
    except Stop as e:
        print("멈춤:", e)
        return 1
    for w in warn:
        print("주의:", w)
    if bad:
        print("멈춤: 고칠 것이 있습니다.\n- " + "\n- ".join(bad))
        return 1
    print("원고 검사 통과" if argv[0] == "draft" else "검수 통과. 이제 사람이 읽고 게시합니다.")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))

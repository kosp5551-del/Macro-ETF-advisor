"""기사 목록을 프롬프트에 넣을 글로 바꾸는 일만 한다."""
import json


def articles_block(articles: list[dict], with_scores: bool = False) -> str:
    rows = []
    for a in articles:
        row = {"id": a["sid"], "출처": a["source"], "시각": a["published"][:16], "제목": a["title"]}
        if a.get("summary") and not with_scores:
            row["요약"] = a["summary"]
        if with_scores:
            row.update({k: a[k] for k in ("topic", "region", "growth", "inflation", "risk")})
            row["요약"] = a["ai_summary"]
        rows.append(json.dumps(row, ensure_ascii=False))
    return "<articles>\n" + "\n".join(rows) + "\n</articles>"

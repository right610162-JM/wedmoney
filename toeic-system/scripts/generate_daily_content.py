#!/usr/bin/env python3
"""Batch-generates TOEIC learning content for the PWA in ../content/YYYY-MM-DD.json.

Run this on a machine with internet access (e.g. at home). The generated app
(../index.html) never calls any API itself -- it only reads the JSON files
this script writes, so it works fully offline (closed office networks,
airplane mode, etc.) per the system's offline-first design.

Usage:
    pip install anthropic
    export ANTHROPIC_API_KEY=sk-ant-...
    python3 generate_daily_content.py                  # generate next 30 days
    python3 generate_daily_content.py --days 14         # generate next 14 days
    python3 generate_daily_content.py --mock            # no API calls, placeholder
                                                          # content for testing the app

Model choice: this script defaults to claude-sonnet-5 rather than Anthropic's
general-purpose recommendation of claude-opus-5, because a 30-day batch makes
dozens of calls generating fairly formulaic structured content (vocab lists,
MCQ banks) -- a case where Sonnet's quality is more than sufficient and the
cost difference compounds across every re-run. Override with --model or the
ANTHROPIC_MODEL env var (e.g. claude-opus-5 for higher-quality prose).
"""
import argparse
import json
import os
import re
import sys
import uuid
from datetime import date, datetime, timedelta

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(SCRIPT_DIR)
DEFAULT_CONTENT_DIR = os.path.join(ROOT_DIR, "content")
DEFAULT_DATA_DIR = os.path.join(ROOT_DIR, "data")
DEFAULT_ICS_PATH = os.path.join(ROOT_DIR, "restock-reminder.ics")

DEFAULT_MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5")

# Weekday rotation, matching section 2 of the spec (Monday=0 .. Sunday=6).
WEEKDAY_MODULE = {
    0: "module1",   # Monday: vocab
    1: "module1",   # Tuesday: vocab
    2: "module3",   # Wednesday: grammar
    3: "module3",   # Thursday: grammar (yesterday's mistakes resurface via SRS)
    4: "module2",   # Friday: reading/listening passage
    5: "module3",   # Saturday: reinforcement (extra grammar set)
    6: "module5",   # Sunday: weekly review, no new content
}
WEEKDAY_NAME_ZH = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def load_json(path, default):
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def parse_baseline_range(baseline_str, default=(500, 650)):
    m = re.search(r"(\d{3,4})\s*-\s*(\d{3,4})", baseline_str or "")
    if not m:
        return default
    return int(m.group(1)), int(m.group(2))


def shift_baseline(baseline_str, feedback):
    """Applies a stored difficulty_feedback ('too_hard'|'just_right'|'too_easy')
    to the baseline range before generating this batch. Shifts by 100 TOEIC
    points, clamped to the plausible 250-950 band."""
    lo, hi = parse_baseline_range(baseline_str)
    delta = {"too_hard": -100, "too_easy": 100, "just_right": 0}.get(feedback, 0)
    lo = max(250, min(850, lo + delta))
    hi = max(lo + 100, min(950, hi + delta))
    return f"TOEIC {lo}-{hi}"


# ---------------------------------------------------------------------------
# Anthropic call wrapper
# ---------------------------------------------------------------------------

def call_claude_json(client, model, system_prompt, user_prompt, json_schema):
    """Single-turn call constrained to the given JSON schema. Returns a dict."""
    response = client.messages.create(
        model=model,
        max_tokens=8000,
        system=system_prompt,
        messages=[{"role": "user", "content": user_prompt}],
        output_config={"format": {"type": "json_schema", "schema": json_schema}},
    )
    text = next(b.text for b in response.content if b.type == "text")
    return json.loads(text)


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

VOCAB_ITEM_SCHEMA = {
    "type": "object",
    "properties": {
        "word": {"type": "string"},
        "root_analysis": {"type": "string", "description": "字根/字首/字尾拆解與字源故事，繁體中文說明"},
        "core_meaning": {"type": "string", "description": "核心字義，繁體中文"},
        "collocations": {"type": "array", "items": {"type": "string"}, "minItems": 3, "maxItems": 3},
        "example_sentences": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 2},
        "part5_questions": {
            "type": "array",
            "minItems": 2,
            "maxItems": 2,
            "items": {
                "type": "object",
                "properties": {
                    "question": {"type": "string"},
                    "options": {"type": "array", "items": {"type": "string"}, "minItems": 4, "maxItems": 4},
                    "correct_index": {"type": "integer"},
                    "explanation": {"type": "string", "description": "繁體中文，解釋為何該選項正確"},
                },
                "required": ["question", "options", "correct_index", "explanation"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["word", "root_analysis", "core_meaning", "collocations", "example_sentences", "part5_questions"],
    "additionalProperties": False,
}

VOCAB_BATCH_SCHEMA = {
    "type": "object",
    "properties": {"vocab_items": {"type": "array", "items": VOCAB_ITEM_SCHEMA}},
    "required": ["vocab_items"],
    "additionalProperties": False,
}

GRAMMAR_ITEM_SCHEMA = {
    "type": "object",
    "properties": {
        "question": {"type": "string"},
        "passage_context": {"type": "string", "description": "Part 6/7 需要的短文情境，Part 5 留空字串"},
        "options": {"type": "array", "items": {"type": "string"}, "minItems": 4, "maxItems": 4},
        "correct_index": {"type": "integer"},
        "key_reasoning": {"type": "string", "description": "繁體中文，判定關鍵詞與解題邏輯"},
    },
    "required": ["question", "passage_context", "options", "correct_index", "key_reasoning"],
    "additionalProperties": False,
}

GRAMMAR_BATCH_SCHEMA = {
    "type": "object",
    "properties": {"grammar_items": {"type": "array", "items": GRAMMAR_ITEM_SCHEMA}},
    "required": ["grammar_items"],
    "additionalProperties": False,
}

READING_PASSAGE_SCHEMA = {
    "type": "object",
    "properties": {
        "reading_passage": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "passage_text": {"type": "string", "description": "150-250字商業/技術情境窄式閱讀文章"},
                "listening_script": {"type": "string", "description": "同主題的聽力逐字稿，適合朗讀/TTS"},
                "comprehension_questions": {
                    "type": "array",
                    "minItems": 4,
                    "maxItems": 6,
                    "items": {
                        "type": "object",
                        "properties": {
                            "question": {"type": "string"},
                            "options": {"type": "array", "items": {"type": "string"}, "minItems": 4, "maxItems": 4},
                            "correct_index": {"type": "integer"},
                        },
                        "required": ["question", "options", "correct_index"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["title", "passage_text", "listening_script", "comprehension_questions"],
            "additionalProperties": False,
        }
    },
    "required": ["reading_passage"],
    "additionalProperties": False,
}


# ---------------------------------------------------------------------------
# Content generators (real + mock)
# ---------------------------------------------------------------------------

def gen_vocab(client, model, count, baseline, avoid_words, mock):
    if mock:
        return [
            {
                "word": f"placeholder{i}",
                "root_analysis": "[mock] 字根字首說明",
                "core_meaning": "[mock] 核心字義",
                "collocations": ["collocation A", "collocation B", "collocation C"],
                "example_sentences": ["Example sentence one.", "Example sentence two."],
                "part5_questions": [
                    {"question": f"Mock Q{j}", "options": ["A", "B", "C", "D"], "correct_index": 0, "explanation": "[mock]"}
                    for j in range(2)
                ],
            }
            for i in range(count)
        ]
    system = (
        "你是專業的多益（TOEIC）職場英語教材編寫者。所有說明文字使用繁體中文，"
        "例句與題目使用英文，內容需符合商業/技術職場情境。"
    )
    avoid_note = f"請避免使用以下已教過的單字：{', '.join(avoid_words)}。" if avoid_words else ""
    user = (
        f"請產生 {count} 個難度為 {baseline} 的多益高頻職場英文單字，每個單字需包含：\n"
        "1. 字根/字首/字尾拆解＋字源故事（繁體中文）\n"
        "2. 核心字義（繁體中文）＋3 個職場搭配詞（英文）\n"
        "3. 2 句商業/技術情境例句（英文）\n"
        "4. 2 題 Part 5 詞性/字根選擇題（4選項，含正確答案索引與繁中解析）\n"
        f"{avoid_note}"
    )
    data = call_claude_json(client, model, system, user, VOCAB_BATCH_SCHEMA)
    return data["vocab_items"]


def gen_grammar(client, model, count, baseline, mock):
    if mock:
        return [
            {
                "question": f"Mock grammar question {i}",
                "passage_context": "",
                "options": ["A", "B", "C", "D"],
                "correct_index": 0,
                "key_reasoning": "[mock] 判定關鍵詞",
            }
            for i in range(count)
        ]
    system = (
        "你是專業的多益（TOEIC）職場英語教材編寫者。題目與選項使用英文，"
        "解析使用繁體中文，情境需符合商業/技術職場。"
    )
    user = (
        f"請產生 {count} 題難度為 {baseline} 的多益 Part 5-7 風格文法與詞彙選擇題"
        "（可混合單句文法題與短文克漏字題），每題包含題目、4個選項、正確答案索引，"
        "以及繁體中文的判定關鍵詞說明（key_reasoning，需指出關鍵詞與解題邏輯）。"
        "若為 Part5 單句題，passage_context 留空字串；若為 Part6/7 克漏字題，"
        "passage_context 放入短文情境。"
    )
    data = call_claude_json(client, model, system, user, GRAMMAR_BATCH_SCHEMA)
    return data["grammar_items"]


def gen_reading(client, model, baseline, mock):
    if mock:
        return {
            "title": "[mock] Passage title",
            "passage_text": "[mock] passage text.",
            "listening_script": "[mock] listening script.",
            "comprehension_questions": [
                {"question": f"Mock Q{i}", "options": ["A", "B", "C", "D"], "correct_index": 0} for i in range(4)
            ],
        }
    system = (
        "你是專業的多益（TOEIC）職場英語教材編寫者。文章與逐字稿使用英文，"
        "情境需符合商業/技術職場，篇幅精簡（窄式閱讀）。"
    )
    user = (
        f"請產生 1 篇難度為 {baseline} 的多益窄式閱讀文章（150-250字，商業/技術職場情境），"
        "並附上同主題的聽力逐字稿（listening_script，適合朗讀），"
        "以及 4-6 題閱讀理解選擇題（4個選項＋正確答案索引）。"
    )
    data = call_claude_json(client, model, system, user, READING_PASSAGE_SCHEMA)
    return data["reading_passage"]


# ---------------------------------------------------------------------------
# ICS reminder file
# ---------------------------------------------------------------------------

def write_ics_reminder(ics_path, reminder_date, stock_through_date):
    uid = str(uuid.uuid4())
    dtstamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    dt_value = reminder_date.strftime("%Y%m%d")
    ics = (
        "BEGIN:VCALENDAR\r\n"
        "VERSION:2.0\r\n"
        "PRODID:-//toeic-system//generate_daily_content//ZH-TW\r\n"
        "BEGIN:VEVENT\r\n"
        f"UID:{uid}\r\n"
        f"DTSTAMP:{dtstamp}\r\n"
        f"DTSTART;VALUE=DATE:{dt_value}\r\n"
        f"DTEND;VALUE=DATE:{dt_value}\r\n"
        "SUMMARY:該補 TOEIC 學習內容了\r\n"
        f"DESCRIPTION:目前內容庫存將於 {stock_through_date.isoformat()} 用完，"
        "請在有網路的環境重新執行 generate_daily_content.py 補充內容。\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )
    with open(ics_path, "w", encoding="utf-8", newline="") as f:
        f.write(ics)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--days", type=int, default=None, help="要產生的天數 (預設讀取 settings.json 的 content_stock_days，否則 30)")
    parser.add_argument("--start-date", type=str, default=None, help="起始日期 YYYY-MM-DD (預設: 今天)")
    parser.add_argument("--content-dir", type=str, default=DEFAULT_CONTENT_DIR)
    parser.add_argument("--data-dir", type=str, default=DEFAULT_DATA_DIR)
    parser.add_argument("--ics-path", type=str, default=DEFAULT_ICS_PATH)
    parser.add_argument("--model", type=str, default=DEFAULT_MODEL)
    parser.add_argument("--overwrite", action="store_true", help="覆寫已存在的當日內容檔（預設會跳過已存在的日期）")
    parser.add_argument("--mock", action="store_true", help="不呼叫 API，產生佔位內容，用於離線測試 App")
    args = parser.parse_args()

    settings_path = os.path.join(args.data_dir, "settings.json")
    vocab_bank_path = os.path.join(args.data_dir, "vocab-bank.json")
    settings = load_json(settings_path, {})
    vocab_bank = load_json(vocab_bank_path, [])

    days = args.days or settings.get("content_stock_days", 30)
    start_date = datetime.strptime(args.start_date, "%Y-%m-%d").date() if args.start_date else date.today()
    stock_warning_threshold = settings.get("stock_warning_threshold", 7)

    baseline = settings.get("difficulty_baseline", "TOEIC 500-650")
    feedback = settings.get("last_difficulty_feedback")
    if feedback and isinstance(feedback, dict) and feedback.get("feedback"):
        baseline = shift_baseline(baseline, feedback["feedback"])
        print(f"套用上次難度回饋 ({feedback['feedback']})，新難度基準：{baseline}")

    client = None
    if not args.mock:
        try:
            import anthropic
        except ImportError:
            print("錯誤：找不到 anthropic 套件。請先執行 `pip install anthropic`，或加上 --mock 進行離線測試。", file=sys.stderr)
            sys.exit(1)
        client = anthropic.Anthropic()

    avoid_words = [v["word"] for v in vocab_bank[-200:]] if vocab_bank else []

    generated_dates = []
    for i in range(days):
        d = start_date + timedelta(days=i)
        out_path = os.path.join(args.content_dir, f"{d.isoformat()}.json")
        if os.path.exists(out_path) and not args.overwrite:
            generated_dates.append(d)
            continue

        weekday = d.weekday()
        module = WEEKDAY_MODULE[weekday]
        print(f"產生 {d.isoformat()} ({WEEKDAY_NAME_ZH[weekday]}, {module}) ...")

        vocab_items, grammar_items, reading_passage, notes = [], [], None, ""

        if module == "module1":
            new_words = gen_vocab(client, args.model, 10, baseline, avoid_words, args.mock)
            vocab_items = new_words
            avoid_words = avoid_words + [w["word"] for w in new_words]
        elif module == "module3":
            count = 10 if weekday == 5 else 15
            grammar_items = gen_grammar(client, args.model, count, baseline, args.mock)
            notes = "加碼複習：可依自身聽力/文法弱項調整練習量" if weekday == 5 else ""
        elif module == "module2":
            reading_passage = gen_reading(client, args.model, baseline, args.mock)
            notes = "完成後請在 App 中回答「這篇難度合適嗎」，將回饋套用到下次批次產生"
        elif module == "module5":
            notes = "本週複習日：無新內容，請在 App 中完成本週單字與錯題總複習"

        day_content = {
            "date": d.isoformat(),
            "weekday": WEEKDAY_NAME_ZH[weekday],
            "primary_module": module,
            "vocab_items": vocab_items,
            "grammar_items": grammar_items,
            "reading_passage": reading_passage,
            "notes": notes,
        }
        save_json(out_path, day_content)
        generated_dates.append(d)

    stock_through = max(generated_dates) if generated_dates else start_date
    reminder_offset = max(1, days - stock_warning_threshold)
    reminder_date = start_date + timedelta(days=reminder_offset)
    write_ics_reminder(args.ics_path, reminder_date, stock_through)
    print(f"已更新行事曆提醒檔：{args.ics_path}（提醒日：{reminder_date.isoformat()}）")

    settings["difficulty_baseline"] = baseline
    settings["last_difficulty_feedback"] = None
    settings["last_batch_generated_at"] = datetime.now().isoformat(timespec="seconds")
    settings["last_batch_generated_through"] = stock_through.isoformat()
    settings.setdefault("content_stock_days", days)
    settings.setdefault("stock_warning_threshold", stock_warning_threshold)
    settings.setdefault("module_scope", ["module1", "module2", "module3", "module5"])
    save_json(settings_path, settings)

    print(f"完成。內容庫存至 {stock_through.isoformat()}。")


if __name__ == "__main__":
    main()

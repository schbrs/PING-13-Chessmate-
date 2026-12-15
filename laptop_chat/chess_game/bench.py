"""Benchmark: can the LLM understand a chess position and comment it correctly?

Two modes: "alone" (the LLM only gets the position) and "stockfish" (it also gets Stockfish's
review of the move as French facts; the benchmark uses the review stored in positions_truth.json).

    python -m chess_game.bench                       # both approaches, model of chess_config.toml (Mistral 24B)
    python -m chess_game.bench --limit 5             # quick check on the first 5 positions
Optional: --models a,b tests several models; --also-load MODEL keeps another model loaded during
the test (to measure whether two models fit in the GPU together).
For each model and each position of positions_truth.json: one free comment and one quiz
(JSON), scored against Stockfish. Writes a Markdown report and the raw results to chess_game/reports/.
"""
from __future__ import annotations

import argparse
import json
import time
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

import chess

from chess_game import truth as truth_file
from chess_game.analysis import MoveReview
from chess_game.commentator import MODES, Commentator, LlmError, load_config, make_llm
from chess_game.score import score_comment, score_quiz
from chessmate_chat.llm import OllamaChat

HERE = Path(__file__).resolve().parent
GB = 1024 ** 3


def run_position(commentator: Commentator, entry: dict) -> dict:
    board, move, t = entry["board"], entry["move"], entry["truth"]
    chessmate = not board.turn
    row = {"id": entry["id"], "theme": entry.get("theme", ""), "move": t["move_san"],
           "truth_quality": t["quality"], "truth_better": t["better"], "best": t["best_san"]}
    t0 = time.monotonic()
    first, parts = None, []
    try:
        for piece in commentator.comment(board, move, chessmate):
            first = first or time.monotonic()
            parts.append(piece)
        row["comment"] = "".join(parts).strip()
        row["error"] = ""
    except LlmError as e:
        row["comment"], row["error"] = "", str(e)
    end = time.monotonic()
    row["first_s"] = round((first or end) - t0, 2)
    row["comment_s"] = round(end - t0, 2)
    row["comment_score"] = score_comment(row["comment"], board, move, t)

    t1 = time.monotonic()
    try:
        quiz, raw = commentator.quiz(board, move, chessmate)
    except LlmError as e:
        quiz, raw = None, f"ERROR: {e}"
    row["quiz_s"] = round(time.monotonic() - t1, 2)
    row["quiz_raw"] = raw
    row["quiz"] = quiz
    row["quiz_score"] = score_quiz(t, quiz, board)
    return row


def summarize(rows: list[dict]) -> dict:
    n = len(rows)
    q = [r["quiz_score"] for r in rows]
    c = [r["comment_score"] for r in rows]

    def frac(values: Iterable[object]) -> str:
        values = [v for v in values if v is not None]
        return f"{sum(bool(v) for v in values)}/{len(values)}" if values else "–"

    def mean(key: str) -> str:
        return f"{sum(r[key] for r in rows) / n:.2f} s" if n else "–"

    return {
        "json_ok": frac(s["json_ok"] for s in q),
        "advantage_ok": frac(s["advantage_ok"] for s in q),
        "quality_ok": frac(s["quality_ok"] for s in q),
        "blunder_found": frac(s["blunder_found"] for s in q),
        "quiz_false_alarm": frac(s["false_alarm"] for s in q),
        "move_legal": frac(s["move_legal"] for s in q),
        "move_ok": frac(s["move_ok"] for s in q),
        "notation": frac(bool(s["notation"]) for s in c),
        "wrong_pieces": f"{sum(len(s['wrong_pieces']) for s in c)}/{sum(s['piece_mentions'] for s in c)}",
        "warned": frac(s["warned"] for s in c),
        "comment_false_alarm": frac(s["false_alarm"] for s in c),
        "too_long": frac(s["too_long"] for s in c),
        "errors": sum(bool(r["error"]) for r in rows),
        "first_s": mean("first_s"), "comment_s": mean("comment_s"), "quiz_s": mean("quiz_s"),
    }


def memory_text(loaded: list[dict]) -> str:
    if not loaded:
        return "not reported"
    parts = []
    for m in loaded:
        size, vram = m["size"] or 0, m["size_vram"] or 0
        gpu = f"{100 * vram / size:.0f}% GPU" if size else "?"
        parts.append(f"{m['name']} {vram / GB:.1f} GB ({gpu})")
    total = sum((m["size_vram"] or 0) for m in loaded) / GB
    return "; ".join(parts) + f" — total {total:.1f} GB"


def write_report(results: list[dict], args: argparse.Namespace, out_dir: Path) -> Path:
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
    out_dir.mkdir(parents=True, exist_ok=True)
    base = out_dir / f"{stamp}-chess-bench"
    base.with_suffix(".json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")

    lines = [f"# Chess commentator benchmark — {stamp}", "",
             f"Positions: {results[0]['n'] if results else 0} (`{Path(args.positions).name}`). "
             f"Correct answers: Stockfish (see `truth.py`). Raw results: `{base.with_suffix('.json').name}`.",
             "", "Modes: **alone** = the LLM only gets the position and the move; **stockfish** = it also gets "
             "Stockfish's review of the move as French facts (so its quiz mostly measures whether it repeats "
             "the facts faithfully, and the comment whether it explains them well).",
             "", "## Understanding (quiz, JSON answers)", "",
             "| Model | Mode | Valid JSON | Who is better | Move quality | Blunders found | False alarms "
             "| Suggested move legal | Suggested move good |",
             "|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        s = r["summary"]
        lines.append(f"| `{r['model']}` | {r['mode']} | {s['json_ok']} | {s['advantage_ok']} | {s['quality_ok']} "
                     f"| {s['blunder_found']} | {s['quiz_false_alarm']} | {s['move_legal']} | {s['move_ok']} |")
    lines += ["", "## Comments, speed and GPU memory", "",
              "| Model | Mode | Compact notation | Pieces not on the board | Blunders pointed out "
              "| False alarms | Over 2 sentences | 1st word | Comment | Quiz | Errors |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        s = r["summary"]
        lines.append(f"| `{r['model']}` | {r['mode']} | {s['notation']} | {s['wrong_pieces']} | {s['warned']} "
                     f"| {s['comment_false_alarm']} | {s['too_long']} | {s['first_s']} | {s['comment_s']} "
                     f"| {s['quiz_s']} | {s['errors']} |")
    lines += ["", "GPU memory after each run (`ollama ps`):", ""]
    for r in results:
        lines.append(f"- `{r['model']}` ({r['mode']}): {memory_text(r['loaded'])}")
    lines += ["", "How to read: *x/y* = correct out of the positions where the question applies. "
              "\"Pieces not on the board\" = mentions like \"ton fou en c4\" where no bishop is on c4, before or "
              "after the move. \"False alarms\" = a good move called a mistake.", ""]

    for r in results:
        lines += [f"## Details — `{r['model']}`, mode {r['mode']}", "",
                  "| Position | Move | Stockfish | LLM quality | LLM better move | Comment | Problems | Manual score (0-2) |",
                  "|---|---|---|---|---|---|---|---|"]
        for row in r["rows"]:
            qs, cs = row["quiz_score"], row["comment_score"]
            quiz = row["quiz"] or {}
            problems = []
            if cs["notation"]:
                problems.append("notation " + ", ".join(cs["notation"]))
            if cs["wrong_pieces"]:
                problems.append("invented: " + ", ".join(cs["wrong_pieces"]))
            if cs["warned"] is False:
                problems.append("blunder not pointed out")
            if cs["false_alarm"]:
                problems.append("false alarm")
            if row["error"]:
                problems.append("error: " + row["error"][:60])
            if not qs["move_legal"] and quiz:
                problems.append("illegal suggestion")
            comment = row["comment"].replace("|", "/").replace("\n", " ")
            lines.append(f"| {row['id']} | {row['move']} | {row['truth_quality']}, best {row['best']} "
                         f"| {quiz.get('qualite', '–')} | {qs['suggested'] or '–'} | {comment} "
                         f"| {'; '.join(problems) or '–'} | |")
        lines.append("")
    report = base.with_suffix(".md")
    report.write_text("\n".join(lines), encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Chess commentator benchmark (LLM vs Stockfish answers)")
    p.add_argument("--config", default=None, help="chess_config.toml")
    p.add_argument("--models", help="comma-separated Ollama models (default: [commentator] model)")
    p.add_argument("--modes", default=",".join(MODES), help=f"comma-separated, among: {', '.join(MODES)}")
    p.add_argument("--positions", default=str(truth_file.TRUTH))
    p.add_argument("--limit", type=int, help="only the first N positions (quick check)")
    p.add_argument("--also-load", help="keep this model loaded during the test (e.g. the conversation model)")
    p.add_argument("--out", default=str(HERE / "reports"))
    args = p.parse_args(argv)

    cfg = load_config(args.config) if args.config else load_config()
    models = [m.strip() for m in (args.models or cfg["commentator"]["model"]).split(",") if m.strip()]
    modes = [m.strip() for m in args.modes.split(",") if m.strip()]
    entries = truth_file.load(args.positions)[: args.limit]
    stored = {(e["board"].fen(), e["move"].uci()): MoveReview(**e["truth"]) for e in entries}

    def stored_review(board: chess.Board, move: chess.Move) -> MoveReview:
        return stored[(board.fen(), move.uci())]
    admin = OllamaChat(host=cfg["ollama"]["host"])

    results = []
    for model in models:
        cfg["commentator"]["model"] = model
        llm = make_llm(cfg, "commentator")
        try:
            llm.check_model()
            for m in admin.loaded_models():           # start from a clean GPU for honest memory numbers
                if m["name"] not in (model, args.also_load):
                    admin.unload(m["name"])
            if args.also_load:
                OllamaChat(host=cfg["ollama"]["host"], model=args.also_load).warmup()
            t0 = time.monotonic()
            llm.warmup()
            print(f"== {model}: loaded in {time.monotonic() - t0:.1f} s")
        except LlmError as e:
            print(f"== {model}: skipped ({e})")
            continue
        for mode in modes:
            commentator = Commentator(llm, cfg["commentator"]["system_prompt"], mode=mode,
                                      review=stored_review if mode == "stockfish" else None)
            rows = []
            for i, entry in enumerate(entries, 1):
                row = run_position(commentator, entry)
                rows.append(row)
                qs = row["quiz_score"]
                print(f"  [{mode}] {i:>2}/{len(entries)} {row['id']:<28} quality {'ok' if qs['quality_ok'] else '--'}"
                      f"  better {'ok' if qs['advantage_ok'] else '--'}  move {'ok' if qs['move_ok'] else '--'}"
                      f"  {row['comment_s']:.1f} s")
            try:
                loaded = admin.loaded_models()
            except LlmError:
                loaded = []
            results.append({"model": model, "mode": mode, "n": len(rows), "rows": rows,
                            "summary": summarize(rows), "loaded": loaded, "also_load": args.also_load})
    if not results:
        print("Nothing was run (no model available).")
        return 1
    report = write_report(results, args, Path(args.out))
    print(f"\nReport: {report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

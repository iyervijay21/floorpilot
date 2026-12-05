"""floorpilot simulate | ask | skills | serve-mcp"""
from __future__ import annotations

import argparse
import asyncio
import sys

from . import notify, report
from .skills import load_skills


def _ask(args) -> int:
    from .agents import Crew
    from .llm import OpenAICompatibleLLM
    from .tools import LocalTools, MCPTools

    async def run():
        llm = OpenAICompatibleLLM() if args.llm else None
        async with (MCPTools if args.mcp else LocalTools)(args.db) as tools:
            crew = Crew(tools, llm)
            answer = await crew.ask(args.question)
            skill = crew.skills[answer.skill]
            return answer, skill

    answer, skill = asyncio.run(run())
    files = report.save(answer, args.out, pdf=skill.output == "pdf" or args.pdf or bool(args.email))
    print(answer.markdown)
    print(f"--- skill: {answer.skill} | window: {answer.scope.label} | tools: "
          f"{', '.join(c['tool'] for c in answer.tool_calls)} | written by: {answer.written_by} | "
          f"check: {'ok' if answer.check.ok else 'FAILED ' + str(answer.check.unsupported)} "
          f"({answer.check.numbers_checked} numbers)", file=sys.stderr)
    for f in files:
        print(f"wrote {f}", file=sys.stderr)
    if args.email:
        if not answer.check.ok:
            print("not emailing: the answer failed the evidence check", file=sys.stderr)
            return 1
        where = notify.send(args.email, answer.markdown.splitlines()[0].lstrip("# "), answer.markdown,
                            [f for f in files if f.endswith(".pdf")], args.out, dry_run=not args.send)
        print(f"email: {where}", file=sys.stderr)
    return 0 if answer.check.ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="floorpilot", description="Ask questions about a warehouse floor.")
    sub = parser.add_subparsers(dest="command", required=True)

    sim = sub.add_parser("simulate", help="generate RTLS position data")
    sim.add_argument("--db", default="floor.db")
    sim.add_argument("--start", default="2026-12-01", help="first day (YYYY-MM-DD)")
    sim.add_argument("--days", type=int, default=2)
    sim.add_argument("--seed", type=int, default=0)

    ask = sub.add_parser("ask", help="ask a question; the crew picks a skill")
    ask.add_argument("question")
    ask.add_argument("--db", default="floor.db")
    ask.add_argument("--out", default="reports")
    ask.add_argument("--mcp", action="store_true", help="call tools through the MCP server")
    ask.add_argument("--llm", action="store_true", help="write with the LLM in LLM_BASE_URL / LLM_MODEL")
    ask.add_argument("--pdf", action="store_true")
    ask.add_argument("--email", nargs="*", help="recipients; the PDF is attached")
    ask.add_argument("--send", action="store_true", help="really send through SMTP_HOST (default: write .eml)")

    sub.add_parser("skills", help="list skills")
    mcp = sub.add_parser("serve-mcp", help="run the MCP server on stdio")
    mcp.add_argument("--db", default="floor.db")

    args = parser.parse_args(argv)
    if args.command == "simulate":
        from .simulate import simulate_days
        from .store import Store
        rows = simulate_days(Store(args.db), args.start, days=args.days, seed=args.seed)
        print(f"wrote {rows} positions to {args.db}")
        return 0
    if args.command == "skills":
        for s in load_skills().values():
            print(f"{s.name:22} {s.description}")
        return 0
    if args.command == "serve-mcp":
        from . import mcp_server
        sys.argv = ["floorpilot-mcp", "--db", args.db]
        mcp_server.main()
        return 0
    return _ask(args)


if __name__ == "__main__":
    sys.exit(main())

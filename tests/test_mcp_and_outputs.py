import email

from floorpilot import notify, report
from floorpilot.agents import Crew
from floorpilot.tools import LocalTools, MCPTools


async def test_mcp_server_serves_the_same_answers(floor_db):
    async with MCPTools(floor_db) as remote:
        names = await remote.list_tools()
        clock = await remote.call("current_time")
        args = {"start": clock["data_from"], "end": clock["now"]}
        over_mcp = await remote.call("fleet_kpis", args)
    async with LocalTools(floor_db) as local:
        in_process = await local.call("fleet_kpis", args)
    assert {"current_time", "fleet_kpis", "near_misses", "hotspots", "zone_activity"} <= set(names)
    assert over_mcp == in_process


async def test_crew_runs_through_mcp(floor_db):
    async with MCPTools(floor_db) as tools:
        answer = await Crew(tools).ask("What happened in the Main aisle in the last shift?")
    assert answer.skill == "incident-review" and answer.scope.zone == "Main aisle" and answer.check.ok


async def test_pdf_and_dry_run_email(floor_db, tmp_path):
    async with LocalTools(floor_db) as tools:
        answer = await Crew(tools).ask("Safety report for the last shift")
    files = report.save(answer, tmp_path, pdf=True)
    pdf = files[0]
    assert pdf.endswith(".pdf") and open(pdf, "rb").read(5) == b"%PDF-"
    where = notify.send(["ops@example.com"], "Safety report", answer.markdown, [pdf], tmp_path, dry_run=True)
    msg = email.message_from_bytes(open(where, "rb").read())
    assert msg["To"] == "ops@example.com"
    assert [p.get_filename() for p in msg.walk() if p.get_filename()] == [pdf.rsplit("/", 1)[-1]]

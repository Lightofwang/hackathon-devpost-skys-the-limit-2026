# VERIFY.md — worker verification gate

- tests: exit=0 Ran 32 tests in 2.333s  OK
- server start: /usr/bin/python3 -m uvicorn main:app --host 127.0.0.1 --port 46287
- health /api/health: 200 OK
- homepage /: status=200 bytes=35595 title='DraftLens — LoL 宏观侦察与 Fearless Draft 管理系统' (snapshot: verify-homepage.html)
- screenshot: verify-homepage.png (ok)
- screenshot published to docs/screenshot-home.png (hub card)
- endpoint GET /api/grid/status: in OpenAPI ok
- COVERAGE.md: present, 0 incomplete item(s)
- README.md: stale-state markers none

Result: PASS (2026-12-23T02:16:24.178152+00:00)

# VERIFY.md — worker verification gate

- tests: exit=0 Ran 26 tests in 1.288s  OK
- server start: /usr/bin/python3 -m uvicorn main:app --host 127.0.0.1 --port 40891
- health /api/health: 200 OK
- homepage /: status=200 bytes=26113 title='DraftLens — LoL 宏观侦察与 Fearless Draft 管理系统' (snapshot: verify-homepage.html)
- screenshot: verify-homepage.png (ok)
- screenshot published to docs/screenshot-home.png (hub card)
- COVERAGE.md: present, 0 incomplete item(s)
- README.md: stale-state markers none

Result: PASS (2026-12-22T07:14:40.179377+00:00)

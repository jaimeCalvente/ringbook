# Guide notes

Working notes for "Ship it, part 1: from git push to live", built from this reference (branch
`guide/ship-it-part1`). The reader starts from branch `guide/ship-it-part1-start`, where the Dockerfile,
`.dockerignore`, `compose.yml` and the workflows are missing. Every other file comes from that branch, so
the "Files" of each chapter are only the ones the reader writes. Files are never changed by a later
chapter. Chapters 06 to 10 are not built yet.

Reader's machine: Windows 11, PowerShell 7, VS Code, Git, uv 0.13.7, Docker Desktop 4.x (engine 29.9.3
measured), GitHub CLI. Expected counts below were measured on 2026-12-06.

## 01 Run it the plain way first
- Files: none. The project arrives with `git clone` and `git switch`.
- Tests: 578
- Commands: `git switch -c ship-it-part1 origin/guide/ship-it-part1-start`, `uv sync --locked`,
  `uv run ruff check .`, `uv run pytest -q --ignore=tests/test_deploy_files.py`,
  `uv run uvicorn ringbook.app:app_from_env --factory --host 127.0.0.1 --port 8160` (with
  `$env:RINGBOOK_DEMO = "1"` and `$env:RINGBOOK_SEED = "1"` set first), `curl.exe -s http://127.0.0.1:8160/health`.
- Shown, not replayed: `uv run pytest -q tests/test_deploy_files.py` gives 5 failed. Those tests describe
  the files the reader writes in chapters 02 and 03; they are the spec, and they turn green one by one.
- Gotchas: the whole suite takes about two and a half minutes on the author's PC. PowerShell's `curl` is an
  alias for `Invoke-WebRequest` in Windows PowerShell 5.1; type `curl.exe`. Without `RINGBOOK_DEMO=1` the
  app refuses to start and lists the three missing keys; that is deliberate. Strip `VIRTUAL_ENV` if another
  project's environment is active, or uv warns and uses the wrong one.

## 02 A Dockerfile, line by line
- Files: `Dockerfile`, `.dockerignore`.
- Tests: 578 (the app suite does not change); `uv run pytest -q tests/test_deploy_files.py -k runs_as_a_user`: 1 passed.
- Commands: `docker build -t ringbook .`, `docker image ls ringbook`, `docker run --rm ringbook id`,
  `docker run -d --name ringbook-try -p 127.0.0.1:8160:8160 -e RINGBOOK_DEMO=1 ringbook`,
  `curl.exe -s http://127.0.0.1:8160/health`, `docker ps --filter name=ringbook-try`, `docker rm -f ringbook-try`.
- Measured: image 375 MB; `id` prints `uid=10001(ringbook) gid=10001(ringbook)`; `/health` answers
  `{"status":"ok"}` about 3 seconds after `docker run`; Docker marks it healthy after about 6 seconds
  (it checks every 5 seconds during the start period, then every 30).
- Shown, not replayed: `docker run --rm ringbook` without demo mode exits with "Ringbook cannot start" and
  the three missing settings (non-zero exit, so the replay cannot run it as a step).
- Gotchas: the layer order is the point of the chapter: `pyproject.toml` and `uv.lock` are copied and
  installed before the code, so a code change rebuilds in seconds. `--locked` fails the build when
  `uv.lock` is out of date instead of silently resolving new versions. The health check probes 127.0.0.1
  because the app answers only the hosts in `RINGBOOK_ALLOWED_HOSTS`. `-p 127.0.0.1:8160:8160` matters:
  without the address Docker publishes the port on every interface and bypasses the Windows firewall.

## 03 Compose for local and for production
- Files: `compose.yml`, `compose.prod.yml`.
- Tests: 578; `uv run pytest -q tests/test_deploy_files.py`: 5 passed.
- Commands: `docker compose up -d --build --wait`,
  `docker compose ps --format "table {{.Service}}\t{{.Status}}\t{{.Ports}}"`,
  `docker compose exec -e RINGBOOK_NEW_PASSWORD=volume-test-only ringbook python -m ringbook.users add volume-test "Volume Test"`,
  `docker compose down`, `docker compose up -d --wait`, `docker compose exec ringbook python -m ringbook.users list`,
  `Copy-Item deploy/env.example .env`, `docker compose -f compose.prod.yml config --quiet`, `Remove-Item .env`,
  `docker compose down`.
- Measured: both services `(healthy)` within about 6 seconds; ports `127.0.0.1:8160->8160/tcp` and
  `127.0.0.1:8161->8025/tcp`; `volume-test` is still listed after `down` and `up`.
- Gotchas: `docker compose down` keeps named volumes; `down -v` deletes them, data included. The
  production file is validated, not run: its image does not exist until chapter 05. It needs a `.env`
  next to it (`env_file`), hence the copy of `deploy/env.example` and its removal; `.env` is in
  `.gitignore`, never commit it. `${VAR:?message}` makes compose stop with that message when a value is
  missing instead of starting with an empty image name. The prod file publishes 8160 on 127.0.0.1 only,
  for health checks on the server; from outside, Caddy on 80 and 443 is the only way in.

## 04 CI on every push
- Files: `.github/workflows/ci.yml`.
- Tests: 583 with `uv run pytest -q` (the whole suite, deployment tests included, as in CI).
- Commands: `git push -u origin ship-it-part1`, `gh run watch`.
- Verified once on GitHub (needs the author's repository): not yet.
- Gotchas: CI runs the whole suite including `tests/test_deploy_files.py`, so this chapter's push is the
  first time GitHub sees all of it green. A deliberate lint error (an unused import) turns the run red;
  revert it and push again. `concurrency` cancels the older run of the same branch.

## 05 Images in GHCR
- Files: `.github/workflows/release.yml`.
- Tests: 583 with `uv run pytest -q`.
- Commands: `git switch main`, `git merge --ff-only ship-it-part1`, `git push`, `gh run watch`,
  `docker pull ghcr.io/<owner>/ringbook:<commit>`.
- Verified once on GitHub: not yet.
- Gotchas: `workflow_run` triggers only from workflow files on the default branch, so Release does nothing
  until `release.yml` is on `main`. Registry names must be lower case (`${GITHUB_REPOSITORY_OWNER,,}`).
  The image is built from `workflow_run.head_sha`, the commit CI tested, not from the tip of `main`.
  `concurrency: release` without cancelling keeps releases in order, so the `main` tag ends on the
  newest commit.
  The package of a private repository is private: pulling it needs `docker login ghcr.io` with a token
  that has `read:packages` (`gh auth refresh -s read:packages`, then `gh auth token | docker login ghcr.io
  -u <user> --password-stdin`).

## Open questions for chapters 06 to 10
- The domain for `ringbook.<domain>` (chapter 07).
- How the server pulls a private image (chapter 09): a classic token with `read:packages` only, stored on
  the server, or a public package. Recommendation: the token, so the image stays private like the repository.
- `deploy/env.example` defaults to local transcription (`faster_whisper`, `local_only`), which the released
  image does not include. Chapter 08's first start should write the provider choice explicitly.
- `deploy/ringbook-backup.service` and `ringbook-health.service` still point at `/opt/ringbook/deploy`;
  parts 4 and 5 move them to `/srv/ringbook`.

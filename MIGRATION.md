# Move Docker logs to Alloy

Use the section for the collector running on **this host**. Run each step on
the Docker host, check the result, and stop on error. Keep application
containers stable during the handover. No application or database restart is
needed.

## From Promtail 3.4

This procedure covers the original Compose service named `promtail` from
`52bc8e0`, using Docker discovery, the `json-file` driver and
`/tmp/positions.yaml`. It requires local Docker access, Compose v2 or newer,
Git, Python 3.9+ and curl. Check that Promtail is delivering current application
logs to Loki first. Do not use this procedure if Alloy is already installed.

### Prepare a separate checkout

Keep Promtail's original working directory, its `config/config.yml` bind mount
and the container itself. Pulling the new code into that directory removes
Promtail's config. Recreating the old container loses its read positions.

```sh
cd "$HOME/promtail-pharmit"
git fetch origin
git worktree add --track -b alloy-deploy "$HOME/alloy-pharmit" origin/main
cd "$HOME/alloy-pharmit"
test ! -e .env && install -m 600 "$HOME/promtail-pharmit/.env" .env
```

These examples assume a new destination and an old `.env` containing only
`CLIENT_URL`. Otherwise create a private `.env` with that setting alone. Keep
the same Loki destination. Avoid printing the URL or the resolved Compose
configuration. Reserve the project name `alloy-pharmit`, container name `alloy`
and host port `127.0.0.1:12345` for this checkout.

```sh
unset CLIENT_URL COMPOSE_FILE COMPOSE_PROJECT_NAME COMPOSE_REMOVE_ORPHANS
docker compose pull alloy
docker compose run --rm --no-deps alloy validate /etc/alloy/config.alloy
python3 tools/migrate_promtail.py warmup
```

### Check progress

[Alloy reads retained Docker logs from the beginning](https://grafana.com/docs/alloy/latest/reference/components/loki/loki.source.docker/)
when there is no position. Promtail's position file has a different format.
The helper temporarily changes `config/config.alloy` to discard the records
Alloy reads while Promtail continues forwarding. Leave that change in place.
Avoid pulls, commits and redeploys until the switch finishes. Reading the
backlog consumes local I/O and CPU, so monitor the host during this step.

Allow at least one full discovery cycle (60 seconds) and time for both
collectors to save their positions. Repeat the check until it succeeds.

```sh
docker stats --no-stream promtail alloy
python3 tools/migrate_promtail.py check
```

The check compares timestamp cursors for running containers present in either
file. Both collectors must have seen each target. Alloy must reach the older
of the last Promtail timestamp and 30 seconds ago. This tolerates asynchronous
writes. Containers with no cursor in either file are invisible to this check.
For a missing or lagging ID, inspect the target with `docker ps --no-trunc`
and check discovery before proceeding. Cursors show read progress. Verify delivery separately.

### Switch and verify

```sh
python3 tools/migrate_promtail.py enable
```

This rechecks the cursors, restores the committed file and requests an
[in-process reload](https://grafana.com/docs/alloy/latest/reference/http/#-reload).
Promtail stays up. Expect some duplicate entries during this short overlap.
With active application traffic, run the following twice several seconds apart.

```sh
curl -fsS http://127.0.0.1:12345/-/healthy
curl -fsS http://127.0.0.1:12345/metrics |
  grep -E '^loki_write_(sent_entries|dropped_entries|batch_retries)_total'
```

Require increasing sent entries, no growing retries or drops, and recent
application logs with the expected labels in Loki. Health alone only checks
components. Promtail can still supply the entries seen in Loki. Once verified,
stop the original container and confirm **new** application logs continue to
arrive. For example, use `{container_name="your-container-name"}` in Explore.

```sh
docker stop --time 30 promtail
```

Keep the stopped container and original checkout through the rollback window.
Run future updates from `$HOME/alloy-pharmit` with the same project and volume.
Keep the original Git checkout while the new worktree depends on it.

### Abort or roll back

On a failed check keep Promtail running. A failed reload attempts to restore
the warm-up configuration. If the result is uncertain, stop Alloy and verify
Promtail. Start the **same container** if it was stopped. Confirm that Promtail stays up.

```sh
cd "$HOME/alloy-pharmit"
docker start promtail && docker compose stop alloy
```

Verify Loki again. Promtail can resend entries since its last saved cursor.
To retry after an abort, confirm the container belongs to this new project,
then use `docker compose rm -f alloy` to remove only the stopped Alloy container.
Keep the volume. Repeat from `warmup`. Do not remove orphans or volumes.

## From an existing Alloy installation

Skip the Promtail helper. Older versions of this repository stored Alloy
positions in the container's writable layer. Back them up **before** Compose
recreates that container. These steps assume the old default working directory
`/`, storage path `data-alloy/`, and an unused destination volume. Check
`docker inspect -f '{{.Config.WorkingDir}} {{json .Config.Cmd}}' alloy` first.
If the directory is empty it defaults to `/`. Adapt the path for custom storage.
If the host already uses the new named volume, keep it and skip this copy.

From the existing Compose checkout, fetch the new files and image, then stop
Alloy gracefully so it flushes positions. Keep the backup private because it
contains Docker labels.

```sh
git pull --ff-only
docker compose pull alloy
backup="$(mktemp -d)"
docker compose stop alloy
docker cp alloy:/data-alloy/loki.source.docker.default "$backup/"
test -s "$backup/loki.source.docker.default/positions.yml"
```

If the backup is missing, restart the original container with `docker start alloy`
and check its storage path. Proceed only after verifying the backup.

```sh
docker compose create alloy
docker cp "$backup/loki.source.docker.default" alloy:/var/lib/alloy/data/
docker cp alloy:/var/lib/alloy/data/loki.source.docker.default/positions.yml "$backup/verify"
cmp "$backup/loki.source.docker.default/positions.yml" "$backup/verify" &&
  docker compose start alloy
```

Verify delivery as above. Docker cursors have second precision, so the final
second of each stream can repeat. Changed container IDs or discovery labels
can also cause rereads. Docker rotation can remove unread logs during downtime.

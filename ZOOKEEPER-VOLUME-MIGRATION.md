# ZooKeeper volume migration

The Compose file persists ZooKeeper data and transaction logs in external,
explicitly named Docker volumes while Kafka persists its log data in
`kafka_data`. Docker does not copy data when a mount changes from an
image-provided anonymous volume to a named volume. Starting Kafka with an empty
or unrelated ZooKeeper state can produce an `InconsistentClusterIdException`.
External volumes make missing-volume configuration fail fast, but do not
validate the volume contents or cluster identity.

## Choose the installation path

### Fresh installation

For a genuinely fresh install, with no existing Kafka data to preserve, create
the externally managed volumes using the exact names in `.env`:

```bash
cp .env.example .env
docker volume create event-driven-data-platform_zookeeper_data
docker volume create event-driven-data-platform_zookeeper_log
docker compose up -d --build
```

If the volume variables in `.env` are customized, create those exact names
instead. Kafka and ZooKeeper then initialize together. Do not treat an
installation with an existing `kafka_data` volume as fresh, even if its
ZooKeeper external volumes do not exist.

### Existing installation already using the named ZooKeeper volumes

Keep the existing configured ZooKeeper data/log volumes and `kafka_data` volume.
Do not remove or rename them, and do not roll back to anonymous ZooKeeper
volumes while retaining Kafka data. Before maintenance, back up all three
volumes and rehearse restoring copies on an isolated Docker network as described
below.

Discover the exact names configured by Compose without printing the full
configuration (which may contain secrets), then inspect those volumes:

```bash
docker compose config --format json | python -c 'import json,sys; c=json.load(sys.stdin); print("ZooKeeper data:", c["volumes"]["zookeeper_data"]["name"]); print("ZooKeeper log:", c["volumes"]["zookeeper_log"]["name"]); print("Kafka data:", c["volumes"]["kafka_data"]["name"])'
docker volume inspect <zookeeper-data-volume> <zookeeper-log-volume> <kafka-data-volume>
```

Substitute the three exact names printed by the first command. Existing
deployments may use different names from the example defaults.

### Existing installation using anonymous ZooKeeper volumes

Upgrades from legacy anonymous ZooKeeper volumes are unsupported unless the
exact data and transaction-log source volumes still exist and pass the
disposable-clone checks below. Do not run `docker compose up` with the new mount
configuration until the migration has been rehearsed successfully. First
capture the exact source volume names from the still-existing ZooKeeper
container:

```bash
docker inspect zookeeper --format '{{range .Mounts}}{{printf "%s <- %s\n" .Destination .Name}}{{end}}'
```

Record which volume maps to `/var/lib/zookeeper/data` and which maps to
`/var/lib/zookeeper/log`. Do not guess from volume creation dates or copy only
one directory. If the old container is already gone, locate the exact source
volumes from a trusted inventory or backup; otherwise stop and do not proceed.

## Required maintenance and backup

Schedule a maintenance window. Stop event producers and consumers first, then
Kafka, then ZooKeeper. Keep the original volumes and Kafka data intact.

Before copying anything, create and verify backups of:

- The complete ZooKeeper data directory.
- The complete ZooKeeper transaction-log directory.
- The existing Kafka data volume.

Use the volume names recorded above. For example, with a host backup directory
at `./backups` and a Docker-capable helper image:

```bash
mkdir -p ./backups
docker run --rm \
  --mount type=volume,source="$OLD_ZK_DATA_VOLUME",target=/src,readonly \
  --mount type=bind,source="$PWD/backups",target=/backup \
  alpine:3.20 sh -c 'tar -C /src -czf /backup/zookeeper-data.tgz .'
docker run --rm \
  --mount type=volume,source="$OLD_ZK_LOG_VOLUME",target=/src,readonly \
  --mount type=bind,source="$PWD/backups",target=/backup \
  alpine:3.20 sh -c 'tar -C /src -czf /backup/zookeeper-log.tgz .'
docker run --rm \
  --mount type=volume,source="$KAFKA_DATA_VOLUME",target=/src,readonly \
  --mount type=bind,source="$PWD/backups",target=/backup \
  alpine:3.20 sh -c 'tar -C /src -czf /backup/kafka-data.tgz .'
```

Verify each archive can be listed with `tar -tzf` and store the backups outside
the Docker host before migration. Keep the original volumes as rollback
material.

Set `NEW_ZK_DATA_VOLUME` and `NEW_ZK_LOG_VOLUME` to the exact named volumes
that the Compose project will mount. The destinations must be empty; do not
overlay data onto an existing non-empty named volume. With the old services
stopped, copy each source independently:

```bash
docker run --rm \
  --mount type=volume,source="$OLD_ZK_DATA_VOLUME",target=/src,readonly \
  --mount type=volume,source="$NEW_ZK_DATA_VOLUME",target=/dst \
  alpine:3.20 sh -c 'cp -a /src/. /dst/'
docker run --rm \
  --mount type=volume,source="$OLD_ZK_LOG_VOLUME",target=/src,readonly \
  --mount type=volume,source="$NEW_ZK_LOG_VOLUME",target=/dst \
  alpine:3.20 sh -c 'cp -a /src/. /dst/'
```

Keep the existing Kafka volume mounted as-is; do not copy it over or replace
it during the ZooKeeper migration.

## Restore from verified backups

Restore only into empty disposable volumes first, and rehearse the resulting
ZooKeeper/Kafka pair before any maintenance-window cutover. Provision distinct
empty targets for the restored ZooKeeper data, ZooKeeper transaction logs, and
Kafka data. Do not extract an archive over a non-empty or live volume.

With the verified backup archives available under `./backups`, restore each
archive to its matching disposable volume:

```bash
docker run --rm \
  --mount type=bind,source="$PWD/backups",target=/backup,readonly \
  --mount type=volume,source="$RESTORE_ZK_DATA_VOLUME",target=/restore \
  alpine:3.20 sh -c 'tar -C /restore -xzf /backup/zookeeper-data.tgz'
docker run --rm \
  --mount type=bind,source="$PWD/backups",target=/backup,readonly \
  --mount type=volume,source="$RESTORE_ZK_LOG_VOLUME",target=/restore \
  alpine:3.20 sh -c 'tar -C /restore -xzf /backup/zookeeper-log.tgz'
docker run --rm \
  --mount type=bind,source="$PWD/backups",target=/backup,readonly \
  --mount type=volume,source="$RESTORE_KAFKA_DATA_VOLUME",target=/restore \
  alpine:3.20 sh -c 'tar -C /restore -xzf /backup/kafka-data.tgz'
```

The three restore targets must represent one consistent backup set. Preserve
file ownership and permissions when the backup/restore tooling supports it,
and verify the ZooKeeper cluster ID matches Kafka's `meta.properties` before
starting Kafka. Never use a ZooKeeper-only backup with a different Kafka data
volume.

## Copy and rehearse before cutover

Create disposable copies of both ZooKeeper source volumes and the Kafka data
volume. Never use the production volumes as the rehearsal destination. Copy
each volume's contents, preserving ownership and permissions, into a separate
directory or volume mounted at the same path:

- ZooKeeper data copy -> `/var/lib/zookeeper/data`
- ZooKeeper log copy -> `/var/lib/zookeeper/log`
- Kafka data copy -> `/var/lib/kafka/data`

Run the copied ZooKeeper and Kafka containers on a separate Docker network.
Before starting Kafka, inspect the copied Kafka `meta.properties` and query
ZooKeeper's `/cluster/id`. They must contain the same cluster ID. Check both
ZooKeeper paths were copied and that ZooKeeper successfully loaded its
snapshot and replayed its transaction logs.

**Abort the rehearsal and migration** if `/cluster/id` is absent, IDs differ,
either ZooKeeper directory is missing, or Kafka fails to start cleanly. An
absent ZooKeeper ID is not a request to let Kafka create a new one: Kafka can
generate a different ID and then refuse its existing data directory. Do not
edit cluster IDs, delete metadata, or try one-directory-only restores.

Only after the disposable copy passes all checks below should the same
source-to-destination copy be performed during the maintenance window. Keep
Kafka's existing data volume unchanged. Start ZooKeeper first, verify its
cluster ID, then start Kafka.

## Post-migration verification

Verify all of the following before resuming producers:

1. ZooKeeper and Kafka are healthy and Kafka's `meta.properties` ID equals
   ZooKeeper `/cluster/id`.
2. Expected topics and partition assignments are present.
3. Expected consumer groups and committed offsets are present; review lag
   before restarting consumers.
4. On the disposable rehearsal, produce and consume a uniquely identifiable
   synthetic record, and confirm the copied Kafka data remains readable.
5. In the maintenance environment, perform an authorized end-to-end synthetic
   event check and confirm expected processing before restoring normal traffic.

For a disposable cluster, useful checks include:

```bash
docker exec kafka zookeeper-shell zookeeper:2181 get /cluster/id
docker exec kafka sh -c "grep '^cluster.id=' /var/lib/kafka/data/meta.properties"
docker exec kafka kafka-topics --bootstrap-server localhost:9092 --list
docker exec kafka kafka-consumer-groups --bootstrap-server localhost:9092 --list
docker exec kafka kafka-consumer-groups --bootstrap-server localhost:9092 --describe --all-groups
```

Do not delete the old volumes or backups after cutover until the migration is
accepted and the retention period has elapsed.

## If no matching ZooKeeper state can be found

Keep a still-running installation unchanged and do not apply the new Compose
mounts. Recover only from a verified backup whose ZooKeeper cluster ID matches
the retained Kafka `meta.properties`. If no such state or backup exists, the
data cannot be safely joined by changing IDs or deleting metadata. Escalate for
an explicitly approved data-recovery or fresh-cluster plan.

## Troubleshooting missing volumes

If Compose reports that an external ZooKeeper volume does not exist, stop.
Confirm the values of `ZOOKEEPER_DATA_VOLUME` and `ZOOKEEPER_LOG_VOLUME` in
`.env` against the original container's mount inventory. Do not create empty
volumes under the expected names for an initialized Kafka deployment. Restore
the verified backup or copy the exact original ZooKeeper directories as
described above, then rehearse on disposable copies again.

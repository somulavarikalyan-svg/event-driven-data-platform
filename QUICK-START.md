# 🚀 Quick Start Guide - How to Run

## Prerequisites

1. **Install Docker Desktop** (if not already installed)
   - Download from: https://www.docker.com/products/docker-desktop
   - Make sure Docker is running (you'll see Docker icon in system tray)

2. **Verify Docker is working**:
   ```bash
   docker --version
   docker-compose --version
   ```

---

## 📦 Step 1: Fresh Install Only

This quick start is for a new local stack with no existing Kafka data. If this
project already has Kafka/ZooKeeper data, do not run `up` until you have
discovered the existing volume names and validated matching cluster IDs. See
[ZOOKEEPER-VOLUME-MIGRATION.md](./ZOOKEEPER-VOLUME-MIGRATION.md).

Copy `.env.example` to `.env`. Confirm `ZOOKEEPER_DATA_VOLUME` and
`ZOOKEEPER_LOG_VOLUME`, then provision those exact external volumes before
starting Compose. With the example defaults:

```bash
cp .env.example .env
docker volume create event-driven-data-platform_zookeeper_data
docker volume create event-driven-data-platform_zookeeper_log
```

External volumes prevent Compose from silently creating empty replacements if
the configured volume names are missing. They do not prove that the contents
match Kafka's persisted cluster ID.

## 📦 Step 2: Start All Services

Open your terminal in the project directory and run:

```bash
docker compose up -d
```

**What this does:**
- `up` - Starts all services
- `-d` - Runs in detached mode (background)
- Downloads images if not already present (first time takes a few minutes)
- Creates containers, networks, and non-external volumes
- Uses the pre-provisioned ZooKeeper external volumes

**Expected output:**
```
Creating network "de-projct_data-network" ... done
Creating volume "de-projct_postgres_data" ... done
Creating volume "de-projct_kafka_data" ... done
...
Creating postgres ... done
Creating zookeeper ... done
Creating kafka ... done
Creating redis ... done
Creating prometheus ... done
Creating grafana ... done
Creating kafka-ui ... done
Creating redisinsight ... done
```

---

## ✅ Step 3: Verify Services Are Running

Check status of all containers:

```bash
docker compose ps
```

**Expected output:**
```
NAME            IMAGE                              STATUS
postgres        postgres:15-alpine                 Up (healthy)
zookeeper       confluentinc/cp-zookeeper:7.5.0    Up (healthy)
kafka           confluentinc/cp-kafka:7.5.0        Up (healthy)
kafka-ui        provectuslabs/kafka-ui:latest      Up
redis           redis:7-alpine                     Up (healthy)
redisinsight    redis/redisinsight:latest          Up
prometheus      prom/prometheus:latest             Up (healthy)
grafana         grafana/grafana:latest             Up (healthy)
```

**All should show "Up" status** (healthy status may take 30-60 seconds)

---

## 📊 Step 3: Access the Web UIs

### **Kafka UI** - http://localhost:8080
- **What to do**: Browse topics, view messages, monitor consumers
- **No login required**
- Wait 30 seconds after startup for Kafka to fully initialize

### **RedisInsight** - http://localhost:8001
- **What to do**: 
  1. First time: Click "Add Database"
  2. Enter:
     - Host: `redis`
     - Port: `6379`
     - Name: `Local Redis`
  3. Click "Add Redis Database"
- **No login required** (first time setup)

### **Grafana** - http://localhost:3000
- **Username**: `admin`
- **Password**: `admin`
- **What to do**: 
  1. Login with credentials above
  2. Prometheus is already configured as data source
  3. Create dashboards or import pre-built ones

### **Prometheus** - http://localhost:9090
- **What to do**: 
  - View metrics
  - Run PromQL queries
  - Check targets being scraped
- **No login required**

---

## 🔍 Step 4: View Logs (Optional)

### View all logs:
```bash
docker compose logs -f
```

### View logs for specific service:
```bash
docker compose logs -f kafka
docker compose logs -f postgres
docker compose logs -f grafana
```

**Press `Ctrl+C` to exit log view**

---

## 🛑 Step 5: Stop Services

### Stop all services (keeps data):
```bash
docker compose stop
```

### Stop and remove containers (keeps data):
```bash
docker compose down
```

There is no safe one-command data reset for an initialized Kafka/ZooKeeper
stack. In particular, do not use `docker compose down -v` or
`docker system prune --volumes`: Kafka's `kafka_data` may be removed while
external ZooKeeper volumes remain. Follow the [migration runbook](./ZOOKEEPER-VOLUME-MIGRATION.md)
before any recovery or fresh-cluster operation.

---

## 🔄 Common Commands

### Restart a specific service:
```bash
docker compose restart kafka
docker compose restart postgres
```

### Restart all services:
```bash
docker compose restart
```

### Rebuild and restart (if you change config):
```bash
docker compose up -d --build
```

### View resource usage:
```bash
docker stats
```

### Execute commands inside containers:

**PostgreSQL:**
```bash
docker exec -it postgres psql -U postgres -d mydb
```

**Redis:**
```bash
docker exec -it redis redis-cli
```

**Kafka (create topic):**
```bash
docker exec -it kafka kafka-topics --create --topic test-topic --bootstrap-server localhost:9092 --partitions 1 --replication-factor 1
```

**Kafka (list topics):**
```bash
docker exec -it kafka kafka-topics --list --bootstrap-server localhost:9092
```

---

## 🧪 Step 6: Test the Services

### Test PostgreSQL:
```bash
# Connect to PostgreSQL
docker exec -it postgres psql -U postgres -d mydb

# Inside psql, run:
CREATE TABLE users (id SERIAL PRIMARY KEY, name VARCHAR(100));
INSERT INTO users (name) VALUES ('Test User');
SELECT * FROM users;
\q
```

### Test Redis:
```bash
# Connect to Redis
docker exec -it redis redis-cli

# Inside redis-cli, run:
SET mykey "Hello Redis"
GET mykey
KEYS *
EXIT
```

### Test Kafka:
```bash
# Create a topic
docker exec -it kafka kafka-topics --create --topic test-topic --bootstrap-server localhost:9092 --partitions 1 --replication-factor 1

# Produce a message
docker exec -it kafka kafka-console-producer --topic test-topic --bootstrap-server localhost:9092
# Type: Hello Kafka
# Press Enter, then Ctrl+C to exit

# Consume messages
docker exec -it kafka kafka-console-consumer --topic test-topic --from-beginning --bootstrap-server localhost:9092
# You should see: Hello Kafka
# Press Ctrl+C to exit
```

---

## 🐛 Troubleshooting

### Services won't start:
```bash
# Check what's wrong
docker-compose logs

# Check if ports are already in use
lsof -i :5432  # PostgreSQL
lsof -i :9092  # Kafka
lsof -i :6379  # Redis
lsof -i :3000  # Grafana
```

### Port already in use:
- Stop the service using that port, OR
- Change the port mapping in `docker-compose.yml`
  - Example: Change `"5432:5432"` to `"5433:5432"`

### Services show "unhealthy":
- Wait 1-2 minutes (services need time to initialize)
- Check logs: `docker-compose logs [service-name]`
- Restart: `docker-compose restart [service-name]`

### Can't access web UIs:
- Make sure services are running: `docker-compose ps`
- Check if ports are accessible: `curl http://localhost:8080`
- Wait 30-60 seconds after startup

### Out of disk space:
```bash
# Clean up unused Docker resources
docker system prune -a
```

Do not use `docker system prune --volumes` or manually remove Kafka/ZooKeeper
volumes as a routine reset. For intentional fresh-cluster initialization,
first export any needed data and follow the migration runbook.

---

## 📝 Quick Reference

| Action | Command |
|--------|---------|
| Start services | `docker-compose up -d` |
| Stop services | `docker-compose stop` |
| Stop & remove | `docker-compose down` |
| View logs | `docker-compose logs -f` |
| Check status | `docker-compose ps` |
| Restart service | `docker-compose restart [name]` |
| Rebuild | `docker-compose up -d --build` |

| Service | URL | Credentials |
|---------|-----|-------------|
| Kafka UI | http://localhost:8080 | None |
| RedisInsight | http://localhost:8001 | None |
| Grafana | http://localhost:3000 | admin/admin |
| Prometheus | http://localhost:9090 | None |

| Service | Host | Port |
|---------|------|------|
| PostgreSQL | localhost | 5432 |
| Kafka | localhost | 9092 |
| Redis | localhost | 6379 |

---

## 🎯 Next Steps

1. **Explore Kafka UI**: Create topics, send messages, view consumer groups
2. **Connect RedisInsight**: Add your Redis instance and browse keys
3. **Create Grafana Dashboards**: Visualize Prometheus metrics
4. **Write Applications**: Connect your apps to PostgreSQL, Kafka, and Redis
5. **Add Exporters**: Configure Kafka/Redis/Postgres exporters for Prometheus metrics

---

**That's it! Your data engineering stack is now running! 🎉**

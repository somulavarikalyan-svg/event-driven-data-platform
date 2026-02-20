# Docker Compose File - Step-by-Step Explanation

This document explains every line and configuration in the `docker-compose.yml` file.

---

## 📋 **File Structure Overview**

```yaml
version: '3.8'          # Docker Compose file format version
services:               # All containers/services go here
volumes:                # Named volumes for data persistence
networks:               # Network configuration
```

---

## 🔧 **1. Version Declaration**

```yaml
version: '3.8'
```

**What it does**: Specifies the Docker Compose file format version.
- **3.8** is a stable version that supports most modern Docker features
- This tells Docker Compose which syntax and features to expect
- Newer Docker versions may not require this, but it's good practice

---

## 🗄️ **2. PostgreSQL Service**

```yaml
postgres:
  image: postgres:15-alpine
```
**Explanation**: 
- `postgres:` - Service name (used for networking and references)
- `image: postgres:15-alpine` - Uses PostgreSQL version 15 with Alpine Linux (smaller image size)

```yaml
  container_name: postgres
```
**Explanation**: 
- Sets a fixed container name instead of auto-generated one
- Makes it easier to reference: `docker exec -it postgres psql`

```yaml
  environment:
    POSTGRES_USER: postgres
    POSTGRES_PASSWORD: postgres
    POSTGRES_DB: mydb
```
**Explanation**: 
- `POSTGRES_USER` - Creates a database user named "postgres"
- `POSTGRES_PASSWORD` - Sets the password for that user
- `POSTGRES_DB` - Creates a default database called "mydb"
- These are initialization variables (only used on first run)

```yaml
  ports:
    - "5432:5432"
```
**Explanation**: 
- Maps container port 5432 to host port 5432
- Format: `"HOST_PORT:CONTAINER_PORT"`
- Allows external connections: `psql -h localhost -p 5432`

```yaml
  volumes:
    - postgres_data:/var/lib/postgresql/data
```
**Explanation**: 
- `postgres_data` - Named volume (defined at bottom of file)
- `/var/lib/postgresql/data` - Where PostgreSQL stores data inside container
- **Why**: Data persists even if container is deleted
- **Without this**: Data is lost when container stops

```yaml
  networks:
    - data-network
```
**Explanation**: 
- Connects container to custom network "data-network"
- Allows containers to communicate using service names
- Example: `kafka` can connect to `postgres` using hostname "postgres"

```yaml
  healthcheck:
    test: ["CMD-SHELL", "pg_isready -U postgres"]
    interval: 10s
    timeout: 5s
    retries: 5
```
**Explanation**: 
- `test` - Command to check if service is healthy
  - `pg_isready` - PostgreSQL utility that checks if server accepts connections
- `interval: 10s` - Check every 10 seconds
- `timeout: 5s` - Wait max 5 seconds for response
- `retries: 5` - Mark unhealthy after 5 failed checks
- **Why**: Other services can wait for this to be healthy before starting

---

## 🦘 **3. Zookeeper Service**

```yaml
zookeeper:
  image: confluentinc/cp-zookeeper:7.5.0
```
**Explanation**: 
- Uses Confluent's Zookeeper image (official Kafka distribution)
- Version 7.5.0 matches Kafka version for compatibility

```yaml
  environment:
    ZOOKEEPER_CLIENT_PORT: 2181
    ZOOKEEPER_TICK_TIME: 2000
```
**Explanation**: 
- `ZOOKEEPER_CLIENT_PORT` - Port clients connect to (standard: 2181)
- `ZOOKEEPER_TICK_TIME` - Basic time unit in milliseconds (2000ms = 2 seconds)
  - Used for session timeouts and heartbeats

```yaml
  healthcheck:
    test: ["CMD", "nc", "-z", "localhost", "2181"]
```
**Explanation**: 
- `nc -z` - Netcat command to test if port is open
- Checks if Zookeeper is listening on port 2181

**Why Zookeeper?**
- Kafka uses Zookeeper for:
  - Broker coordination
  - Topic configuration
  - Consumer group management
  - Leader election

---

## 📨 **4. Kafka Service**

```yaml
kafka:
  depends_on:
    - zookeeper
```
**Explanation**: 
- Ensures Zookeeper starts BEFORE Kafka
- Kafka cannot function without Zookeeper

```yaml
  ports:
    - "9092:9092"
    - "9093:9093"
```
**Explanation**: 
- `9092` - External access (from your host machine)
- `9093` - Additional port (can be used for different protocols)
- Applications connect via `localhost:9092`

```yaml
  environment:
    KAFKA_BROKER_ID: 1
```
**Explanation**: 
- Unique identifier for this Kafka broker
- In a cluster, each broker has a different ID (1, 2, 3...)
- Single broker setup uses ID 1

```yaml
    KAFKA_ZOOKEEPER_CONNECT: zookeeper:2181
```
**Explanation**: 
- Tells Kafka where to find Zookeeper
- `zookeeper` - Service name (resolved by Docker network)
- `2181` - Zookeeper port
- **Note**: Uses service name, not "localhost" (Docker networking magic!)

```yaml
    KAFKA_ADVERTISED_LISTENERS: PLAINTEXT://localhost:9092,PLAINTEXT_INTERNAL://kafka:29092
```
**Explanation**: 
- **Most Important Kafka Config!**
- Tells clients WHERE to connect to Kafka
- `PLAINTEXT://localhost:9092` - For external clients (your apps)
- `PLAINTEXT_INTERNAL://kafka:29092` - For internal Docker communication
- **Why two?** 
  - External apps use `localhost:9092`
  - Kafka UI (inside Docker) uses `kafka:29092`

```yaml
    KAFKA_LISTENER_SECURITY_PROTOCOL_MAP: PLAINTEXT:PLAINTEXT,PLAINTEXT_INTERNAL:PLAINTEXT
```
**Explanation**: 
- Maps listener names to security protocols
- Both use PLAINTEXT (no encryption)
- In production, you'd use SSL/SASL

```yaml
    KAFKA_INTER_BROKER_LISTENER_NAME: PLAINTEXT_INTERNAL
```
**Explanation**: 
- Which listener brokers use to talk to each other
- Uses internal listener (`kafka:29092`)
- Only relevant in multi-broker clusters

```yaml
    KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR: 1
```
**Explanation**: 
- How many copies of consumer offset data to keep
- `1` = single copy (fine for single broker)
- Production: Use 3+ for redundancy

```yaml
    KAFKA_AUTO_CREATE_TOPICS_ENABLE: "true"
```
**Explanation**: 
- Automatically creates topics when first message is sent
- Convenient for development
- Production: Usually disabled (create topics manually)

```yaml
  volumes:
    - kafka_data:/var/lib/kafka/data
```
**Explanation**: 
- Persists Kafka message logs
- **Without this**: All messages lost on container restart

```yaml
  healthcheck:
    test: ["CMD", "kafka-broker-api-versions", "--bootstrap-server", "localhost:9092"]
```
**Explanation**: 
- Tests if Kafka broker is responding
- `kafka-broker-api-versions` - Kafka utility to check broker health

---

## 🖥️ **5. Kafka UI Service**

```yaml
kafka-ui:
  depends_on:
    - kafka
```
**Explanation**: 
- Waits for Kafka to be ready before starting
- UI needs Kafka to be running

```yaml
  environment:
    KAFKA_CLUSTERS_0_NAME: local
    KAFKA_CLUSTERS_0_BOOTSTRAPSERVERS: kafka:29092
    KAFKA_CLUSTERS_0_ZOOKEEPER: zookeeper:2181
```
**Explanation**: 
- Configures Kafka UI to connect to Kafka
- `KAFKA_CLUSTERS_0_NAME` - Cluster name (can have multiple clusters)
- `KAFKA_CLUSTERS_0_BOOTSTRAPSERVERS` - Uses internal listener (`kafka:29092`)
- `KAFKA_CLUSTERS_0_ZOOKEEPER` - For metadata (topics, partitions info)
- **Why `_0`?** - Array notation (cluster index 0)

---

## 🔴 **6. Redis Service**

```yaml
redis:
  image: redis:7-alpine
```
**Explanation**: 
- Redis version 7 with Alpine Linux (lightweight)

```yaml
  command: redis-server --appendonly yes
```
**Explanation**: 
- Overrides default Redis command
- `--appendonly yes` - Enables AOF (Append Only File) persistence
- **What it does**: Saves every write operation to disk
- **Why**: Data survives container restarts

```yaml
  volumes:
    - redis_data:/data
```
**Explanation**: 
- Persists Redis data and AOF file
- `/data` - Default Redis data directory

```yaml
  healthcheck:
    test: ["CMD", "redis-cli", "ping"]
```
**Explanation**: 
- `redis-cli ping` - Redis command to check if server responds
- Returns "PONG" if healthy

---

## 🔍 **7. RedisInsight Service**

```yaml
redisinsight:
  depends_on:
    - redis
```
**Explanation**: 
- Waits for Redis to start
- UI needs Redis to be available

```yaml
  volumes:
    - redisinsight_data:/data
```
**Explanation**: 
- Stores RedisInsight settings and preferences
- Not Redis data itself (that's in redis_data volume)

---

## 📈 **8. Prometheus Service**

```yaml
prometheus:
  volumes:
    - ./prometheus.yml:/etc/prometheus/prometheus.yml
    - prometheus_data:/prometheus
```
**Explanation**: 
- `./prometheus.yml` - Mounts config file from host
  - Format: `HOST_PATH:CONTAINER_PATH`
  - Changes to file on host reflect in container
- `prometheus_data:/prometheus` - Stores time-series database

```yaml
  command:
    - '--config.file=/etc/prometheus/prometheus.yml'
    - '--storage.tsdb.path=/prometheus'
```
**Explanation**: 
- Overrides default Prometheus command
- `--config.file` - Points to mounted config file
- `--storage.tsdb.path` - Where to store metrics data

```yaml
  healthcheck:
    test: ["CMD", "wget", "--quiet", "--tries=1", "--spider", "http://localhost:9090/-/healthy"]
```
**Explanation**: 
- `wget --spider` - Checks if URL exists without downloading
- `/-/healthy` - Prometheus health endpoint
- Returns 200 if healthy

---

## 📊 **9. Grafana Service**

```yaml
grafana:
  depends_on:
    - prometheus
```
**Explanation**: 
- Waits for Prometheus (Grafana will connect to it)

```yaml
  environment:
    GF_SECURITY_ADMIN_USER: admin
    GF_SECURITY_ADMIN_PASSWORD: admin
    GF_USERS_ALLOW_SIGN_UP: "false"
```
**Explanation**: 
- `GF_SECURITY_ADMIN_USER` - Sets admin username
- `GF_SECURITY_ADMIN_PASSWORD` - Sets admin password
- `GF_USERS_ALLOW_SIGN_UP` - Disables public user registration
- **GF prefix**: Grafana environment variable convention

```yaml
  volumes:
    - grafana_data:/var/lib/grafana
    - ./grafana/provisioning:/etc/grafana/provisioning
```
**Explanation**: 
- `grafana_data` - Stores dashboards, users, settings
- `./grafana/provisioning` - Auto-configures data sources
  - Contains `datasources/prometheus.yml`
  - Grafana automatically connects to Prometheus on startup

---

## 💾 **10. Volumes Section**

```yaml
volumes:
  postgres_data:
  kafka_data:
  redis_data:
  redisinsight_data:
  prometheus_data:
  grafana_data:
```

**Explanation**: 
- Declares named volumes for data persistence
- **Named volumes** vs **bind mounts**:
  - Named volumes: Managed by Docker (better for production)
  - Bind mounts: Direct host path (better for development)
- **What gets stored**:
  - `postgres_data` - Database files
  - `kafka_data` - Message logs
  - `redis_data` - Redis AOF file and data
  - `prometheus_data` - Time-series metrics
  - `grafana_data` - Dashboards and configs
- **Persistence**: Data survives `docker-compose down` (but not `docker-compose down -v`)

---

## 🌐 **11. Networks Section**

```yaml
networks:
  data-network:
    driver: bridge
```

**Explanation**: 
- Creates a custom Docker network named "data-network"
- `bridge` - Default network driver (containers can communicate)
- **Why custom network?**
  - Isolation from other Docker containers
  - Containers can use service names as hostnames
  - Example: `kafka` can connect to `postgres` using hostname "postgres"
- **Without this**: Containers use default network (less organized)

---

## 🔄 **How Services Communicate**

### **Internal Communication (Docker Network)**
```
kafka-ui → kafka:29092          (uses service name)
grafana → prometheus:9090       (uses service name)
kafka → zookeeper:2181          (uses service name)
```

### **External Communication (Host Machine)**
```
Your App → localhost:9092        (Kafka)
Your App → localhost:5432        (PostgreSQL)
Your App → localhost:6379        (Redis)
Browser → localhost:8080         (Kafka UI)
Browser → localhost:3000         (Grafana)
```

---

## 🚀 **Startup Order**

Docker Compose respects `depends_on`:

1. **Zookeeper** starts first (no dependencies)
2. **PostgreSQL** starts (no dependencies)
3. **Redis** starts (no dependencies)
4. **Kafka** starts (waits for Zookeeper)
5. **Prometheus** starts (no dependencies)
6. **Kafka UI** starts (waits for Kafka)
7. **RedisInsight** starts (waits for Redis)
8. **Grafana** starts (waits for Prometheus)

**Note**: `depends_on` only waits for container to start, not for it to be healthy. Health checks help ensure services are actually ready.

---

## 🎯 **Key Concepts Summary**

| Concept | Purpose |
|---------|---------|
| **image** | Which Docker image to use |
| **container_name** | Fixed name for the container |
| **ports** | Expose container ports to host |
| **volumes** | Persistent data storage |
| **networks** | Container communication |
| **environment** | Configuration variables |
| **depends_on** | Startup order |
| **healthcheck** | Service readiness check |
| **command** | Override default startup command |

---

## 💡 **Pro Tips**

1. **Change Passwords**: Update default passwords in production
2. **Resource Limits**: Add `deploy.resources.limits` for production
3. **Restart Policies**: Add `restart: unless-stopped` for auto-restart
4. **Environment Files**: Use `.env` file for sensitive data
5. **Logging**: Add `logging` section to control log output

---

This covers every configuration option in the docker-compose.yml file! 🎉

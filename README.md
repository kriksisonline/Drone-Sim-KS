# Drone Control Simulation

A containerised ArduPilot SITL simulation with a test video stream and a REST API. Everything runs with a single `docker-compose up`.

---

## Project structure

```
project-root/
├── docker-compose.yml
├── ardupilot/
│   ├── Dockerfile
│   └── start.sh
├── video/
│   ├── Dockerfile
│   └── mediamtx.yml
└── api/
    ├── Dockerfile
    ├── main.py
    └── requirements.txt
```

|Container|Role|Ports|
|---|---|---|
|`drone-sitl`|ArduPilot ArduCopter SITL at Riga (56.946, 24.1059)|5760, 14550/udp|
|`drone-video`|FFmpeg test pattern via Mediamtx (1280×720, H.264)|8554 (RTSP), 8888 (HLS)|
|`drone-api`|FastAPI REST bridge to the SITL|8000|

---

## Running

```bash
docker-compose up --build
```

Wait about 30 seconds. Once `drone-api` logs show `Connected to SITL`, everything is up.

---

## Connecting QGroundControl

### ⚠️ Known limitation

ArduPilot's `tcpin` only accepts one TCP connection per port. The API holds the connection on port `5760`, which means **QGC and the API cannot be connected at the same time**. To use QGC, stop the API first (`docker-compose stop api`), then connect QGC. To use the API, disconnect QGC first.

This is a known limitation of the SITL's single-client TCP output. A proper fix would require MAVProxy as a multiplexer, but that introduced its own instability in this setup and was left out.

### Drone telemetry (when API is stopped)

1. Open QGC → **Application Settings → Comm Links → Add**
2. Type: **TCP**, Host: `127.0.0.1`, Port: `5760`
3. Click **OK** → **Connect**

### Video stream (works independently, always)

1. Open QGC → **Application Settings → Video**
2. Source: **RTSP Video Stream**, URL: `rtsp://localhost:8554/drone`

Browser alternative: `http://localhost:8888/drone`

---

## REST API

Base URL: `http://localhost:8000` — interactive docs at `http://localhost:8000/docs`

### `GET /health`

```bash
curl http://localhost:8000/health
# {"status": "ok", "service": "drone-api"}
```

### `GET /status`

```bash
curl http://localhost:8000/status
```

```json
{
  "connected": true,
  "flight_mode": "GUIDED",
  "latitude": 56.946,
  "longitude": 24.1059,
  "altitude_m": 10.0,
  "battery_voltage": 12.58,
  "battery_percent": 95,
  "armed": true
}
```

### `POST /command`

Valid commands: `arm`, `disarm`, `takeoff`, `land`, `guided`

```bash
curl -X POST http://localhost:8000/command \
  -H "Content-Type: application/json" \
  -d '{"command": "guided"}'

curl -X POST http://localhost:8000/command \
  -H "Content-Type: application/json" \
  -d '{"command": "arm"}'

curl -X POST http://localhost:8000/command \
  -H "Content-Type: application/json" \
  -d '{"command": "takeoff"}'
```

```json
{"success": true, "message": "Takeoff command sent (target: 10 m)."}
```

---

## Architecture notes

The task required three containers — SITL, video, and API — orchestrated with docker-compose. Each has incompatible dependencies, so isolation was necessary rather than optional.

The API is written in Python with FastAPI. It connects to ArduPilot over MAVLink and exposes a simple HTTP interface so any client can control the drone without needing to speak MAVLink. MAVLink I/O is blocking, so it runs in a thread pool alongside the async FastAPI server.

Video is handled by Mediamtx, which acts as an RTSP/HLS relay between FFmpeg (generating the test pattern) and QGC.

**Why not UDP or MAVProxy?**

UDP was the first thing tried for QGC — it's the default and should just work. In practice, QGC's UDP auto-connect kept grabbing the same port the API was using, and even with separate ports the packets were unreliable enough that one or both clients would lose telemetry intermittently. TCP was more predictable for the API connection.

MAVProxy was the intended solution for multiplexing — it sits between the SITL and all clients and gives each one its own stream. It worked in theory but turned out to be brittle in Docker: it crashed on startup waiting for a heartbeat from the SITL, the SRTM terrain file download would corrupt and kill the process, and getting the timing right between containers required increasingly hacky workarounds. After several hours of fighting it, the decision was made to drop MAVProxy entirely and connect the API directly to the SITL. The trade-off is that QGC and the API can't run simultaneously, which is an acceptable limitation for a simulation environment.

**Additional components (in progress)**

The repository also contains two experimental components that were scoped beyond the core requirements: a Python/Textual TUI ground station (`ground-station/`) for controlling the drone and viewing telemetry from the terminal, and an RF-over-WebSocket video streamer (`rf-streamer/`) that models the concept of a remote field receiver forwarding video to a distant ground station. Both are functional at a basic level but weren't polished enough to include in the main `docker-compose` setup.

------

Built by *Kristers Šmidiņš* 2026
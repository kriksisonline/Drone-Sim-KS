import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from pymavlink import mavutil

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("drone-api")

# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------

class DroneState:
    connected: bool = False
    flight_mode: str = "UNKNOWN"
    latitude: float = 0.0
    longitude: float = 0.0
    altitude_m: float = 0.0
    battery_voltage: float = 0.0
    battery_percent: int = -1
    armed: bool = False

drone_state = DroneState()
mavlink_connection: Optional[mavutil.mavfile] = None

FLIGHT_MODES: list[str] = [
    "STABILIZE", "ACRO", "ALT_HOLD", "AUTO", "GUIDED",
    "LOITER", "RTL", "LAND", "DRIFT", "RESERVED", "ACRO",
    "SPORT", "AUTOTUNE", "POSHOLD", "BRAKE", "THROW",
    "AVOID_ADSB", "GUIDED_NOGPS", "SMART_RTL", "FLOWHOLD",
    "FOLLOW", "ZIGZAG", "SYSTEMID", "AUTOROTATE", "AUTO_RTL",
]

VALID_COMMANDS = {"arm", "disarm", "takeoff", "land", "guided"}

# ---------------------------------------------------------------------------
# MAVLink background task
# ---------------------------------------------------------------------------

async def _read_mavlink_messages() -> None:
    """Continuously read incoming MAVLink messages and update drone_state."""
    global drone_state, mavlink_connection

    while True:
        if mavlink_connection is None:
            await asyncio.sleep(1)
            continue

        try:
            msg = await asyncio.to_thread(
                mavlink_connection.recv_match,
                blocking=True,
                timeout=0.5,
            )
        except Exception as exc:
            logger.error("recv_match error: %s", exc)
            await asyncio.sleep(1)
            continue

        if msg is None:
            await asyncio.sleep(0.01)
            continue

        mtype = msg.get_type()

        if mtype == "HEARTBEAT":
            drone_state.connected = True
            idx = msg.custom_mode
            drone_state.flight_mode = (
                FLIGHT_MODES[idx] if idx < len(FLIGHT_MODES) else f"MODE_{idx}"
            )
            drone_state.armed = bool(
                msg.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED
            )

        elif mtype == "GLOBAL_POSITION_INT":
            drone_state.latitude = msg.lat / 1e7
            drone_state.longitude = msg.lon / 1e7
            drone_state.altitude_m = msg.relative_alt / 1000.0

        elif mtype == "BATTERY_STATUS":
            if msg.voltages:
                drone_state.battery_voltage = msg.voltages[0] / 1000.0
            drone_state.battery_percent = msg.battery_remaining


async def _connect_and_run() -> None:
    """Connect to ArduPilot SITL, request telemetry streams, then read forever."""
    global mavlink_connection

    for attempt in range(1, 41):
        try:
            logger.info("Connecting to SITL (attempt %d/40)…", attempt)
            conn = mavutil.mavlink_connection(
                "tcp:ardupilot:5760", dialect="ardupilotmega"
            )
            await asyncio.to_thread(conn.wait_heartbeat)

            conn.mav.request_data_stream_send(
                conn.target_system,
                conn.target_component,
                mavutil.mavlink.MAV_DATA_STREAM_ALL,
                10,
                1,
            )

            mavlink_connection = conn
            logger.info(
                "Connected to SITL (sys=%d comp=%d)",
                conn.target_system,
                conn.target_component,
            )
            await _read_mavlink_messages()
            return  
        except Exception as exc:
            logger.warning("Attempt %d failed: %s", attempt, exc)
            await asyncio.sleep(2)

    logger.error("Could not connect to SITL after 40 attempts — giving up.")


# ---------------------------------------------------------------------------
# App lifecycle
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(_connect_and_run())
    yield
    task.cancel()
    if mavlink_connection:
        mavlink_connection.close()


app = FastAPI(
    title="Drone Control API",
    description=(
        "REST interface for the ArduPilot SITL simulation. "
        "Exposes drone telemetry and accepts basic flight commands."
    ),
    version="1.0.0",
    lifespan=lifespan,
)


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class StatusResponse(BaseModel):
    connected: bool
    flight_mode: str
    latitude: float
    longitude: float
    altitude_m: float
    battery_voltage: float
    battery_percent: int
    armed: bool

    model_config = {"json_schema_extra": {"example": {
        "connected": True,
        "flight_mode": "GUIDED",
        "latitude": 56.946,
        "longitude": 24.1059,
        "altitude_m": 10.0,
        "battery_voltage": 12.58,
        "battery_percent": 95,
        "armed": True,
    }}}


class CommandRequest(BaseModel):
    command: str

    model_config = {"json_schema_extra": {"example": {"command": "arm"}}}


class CommandResponse(BaseModel):
    success: bool
    message: str


class ErrorResponse(BaseModel):
    detail: str


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _require_connection() -> None:
    if mavlink_connection is None or not drone_state.connected:
        raise HTTPException(
            status_code=503,
            detail="No active MAVLink connection. The drone may still be booting — try again in a few seconds.",
        )


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@app.get(
    "/health",
    summary="Health check",
    response_description="Service is up",
)
async def health_check():
    """Returns 200 as long as the API process is running."""
    return {"status": "ok", "service": "drone-api"}


@app.get(
    "/status",
    response_model=StatusResponse,
    summary="Drone telemetry",
    responses={503: {"model": ErrorResponse}},
)
async def get_status() -> StatusResponse:
    """
    Returns the latest telemetry snapshot received from the SITL.
    All values are zero/unknown until the first MAVLink heartbeat arrives.
    """
    return StatusResponse(
        connected=drone_state.connected,
        flight_mode=drone_state.flight_mode,
        latitude=drone_state.latitude,
        longitude=drone_state.longitude,
        altitude_m=drone_state.altitude_m,
        battery_voltage=drone_state.battery_voltage,
        battery_percent=drone_state.battery_percent,
        armed=drone_state.armed,
    )


@app.post(
    "/command",
    response_model=CommandResponse,
    summary="Send a flight command",
    responses={
        400: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
async def send_command(body: CommandRequest) -> CommandResponse:
    """
    Sends a MAVLink command to the simulated drone.

    Valid commands: `arm`, `disarm`, `takeoff`, `land`, `guided`

    Note: `takeoff` requires the drone to be armed and in GUIDED mode first.
    """
    _require_connection()

    cmd = body.command.lower().strip()
    if cmd not in VALID_COMMANDS:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown command '{cmd}'. Valid commands are: {', '.join(sorted(VALID_COMMANDS))}.",
        )

    mav = mavlink_connection.mav  
    sys_id = mavlink_connection.target_system  
    comp_id = mavlink_connection.target_component  

    try:
        if cmd == "arm":
            mav.command_long_send(
                sys_id, comp_id,
                mavutil.mavlink.MAV_CMD_COMPONENT_ARM_DISARM,
                0, 1, 0, 0, 0, 0, 0, 0,
            )
            return CommandResponse(success=True, message="Arm command sent.")

        if cmd == "disarm":
            mav.command_long_send(
                sys_id, comp_id,
                mavutil.mavlink.MAV_CMD_COMPONENT_ARM_DISARM,
                0, 0, 0, 0, 0, 0, 0, 0,
            )
            return CommandResponse(success=True, message="Disarm command sent.")

        if cmd == "takeoff":
            mav.command_long_send(
                sys_id, comp_id,
                mavutil.mavlink.MAV_CMD_NAV_TAKEOFF,
                0, 0, 0, 0, 0, 0, 0, 10.0,
            )
            return CommandResponse(success=True, message="Takeoff command sent (target: 10 m).")

        if cmd == "land":
            mav.command_long_send(
                sys_id, comp_id,
                mavutil.mavlink.MAV_CMD_NAV_LAND,
                0, 0, 0, 0, 0, 0, 0, 0,
            )
            return CommandResponse(success=True, message="Land command sent.")

        if cmd == "guided":
            mav.command_long_send(
                sys_id, comp_id,
                mavutil.mavlink.MAV_CMD_DO_SET_MODE,
                0,
                mavutil.mavlink.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED,
                4, 0, 0, 0, 0, 0,
            )
            return CommandResponse(success=True, message="Switched to GUIDED mode.")

    except Exception as exc:
        logger.exception("Failed to send command '%s'", cmd)
        raise HTTPException(
            status_code=500,
            detail=f"Failed to send command to drone: {exc}",
        ) from exc

    # unreachable, but keeps type-checker happy
    raise HTTPException(status_code=500, detail="Unexpected error.")


@app.exception_handler(Exception)
async def unhandled_exception_handler(request, exc: Exception):
    logger.exception("Unhandled exception on %s", request.url)
    return JSONResponse(
        status_code=500,
        content={"detail": "An unexpected server error occurred."},
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
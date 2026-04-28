"""python -m memory_pulse.hub → start the hub server on :8200"""
import uvicorn


def main() -> None:
    uvicorn.run(
        "memory_pulse.hub.server:app",
        host="0.0.0.0",
        port=8200,
        reload=False,
        log_level="info",
    )


if __name__ == "__main__":
    main()

import uvicorn

from .config import Settings


def main() -> None:
    uvicorn.run("faris_gateway.app:app", host="127.0.0.1", port=Settings.from_env().port, log_level="info")


if __name__ == "__main__":
    main()

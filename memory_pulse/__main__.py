"""Entry point: python -m memory_pulse"""


def main() -> None:
    from memory_pulse.app import MemoryPulseApp
    app = MemoryPulseApp()
    app.run()


if __name__ == "__main__":
    main()

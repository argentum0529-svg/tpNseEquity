import asyncio
import json
import socket
import tempfile
import threading
import time
import unittest
from datetime import date
from pathlib import Path
from typing import Any

from websockets.asyncio.client import connect
from websockets.asyncio.server import serve

from client import Plant, Subscriber, SubscriberBook
from uts.helpers import FakeBroker, bar, collect, make_config


def _four_bars(_config: dict[str, Any]) -> list[dict[str, str]]:
    return [bar(day) for day in range(1, 5)]


def _plant(run_mode: str = "HISTORICAL", **kwargs: Any) -> tuple[Plant, Path]:
    holder = tempfile.TemporaryDirectory()
    folder = Path(holder.name)
    plant_kwargs = {key: kwargs.pop(key) for key in ("historical_bars", "live_ticks", "broker") if key in kwargs}
    plant = Plant(make_config(run_mode, **kwargs), folder, **plant_kwargs)
    plant._holder = holder  # type: ignore[attr-defined]
    return plant, folder


class TestSubscriberBook(unittest.TestCase):
    def test_keeps_two_identifiers(self) -> None:
        book = SubscriberBook()
        book.remember("one", {"instruments": ["RELIANCE"]})
        book.remember("two", {"instruments": ["TCS"]})
        self.assertEqual(book.get("one")["instruments"], ["RELIANCE"])
        self.assertEqual(book.get("two")["instruments"], ["TCS"])


class TestPlantHandle(unittest.TestCase):
    def test_historical_socket_sends_four_bars_and_end(self) -> None:
        plant, _ = _plant(historical_bars=_four_bars)
        frames = asyncio.run(collect(plant, {"mode": "historical", "frequency": "day", "instruments": ["RELIANCE"]}))
        self.assertEqual([frame["type"] for frame in frames], ["bar", "bar", "bar", "bar", "end"])
        self.assertEqual(plant.book.get("t")["instruments"], ["RELIANCE"])

    def test_two_subscribers_receive_the_same_stream(self) -> None:
        release = threading.Event()

        def bars(_config: dict[str, Any]) -> list[dict[str, str]]:
            release.wait(5)
            return _four_bars(_config)

        plant, _ = _plant(historical_bars=bars)

        async def read(port: int, name: str) -> list[dict[str, Any]]:
            async with connect(f"ws://127.0.0.1:{port}") as socket_:
                await socket_.send(json.dumps({"type": "subscribe", "identifier": name, "config": {}}))
                frames = []
                while True:
                    frame = json.loads(await asyncio.wait_for(socket_.recv(), 5))
                    frames.append(frame)
                    if frame["type"] == "end":
                        return frames

        async def scenario() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
            server = await serve(plant.handle, "127.0.0.1", 0)
            port = server.sockets[0].getsockname()[1]
            try:
                first = asyncio.create_task(read(port, "one"))
                second = asyncio.create_task(read(port, "two"))
                for _ in range(200):
                    if len(plant.subscribers) == 2:
                        break
                    await asyncio.sleep(0.01)
                release.set()
                return await first, await second
            finally:
                release.set()
                server.close()
                await server.wait_closed()

        one, two = asyncio.run(scenario())
        self.assertEqual(one, two)
        self.assertEqual(len(one), 5)

    def test_a_subscriber_can_narrow_to_some_instruments(self) -> None:
        def rows(_config: dict[str, Any]) -> list[dict[str, str]]:
            return [bar(2, "RELIANCE"), bar(2, "TCS"), bar(3, "TCS")]

        plant, _ = _plant(historical_bars=rows, instruments=["RELIANCE", "TCS"])
        frames = asyncio.run(collect(plant, {"instruments": ["TCS"]}))
        self.assertEqual([frame.get("instrument") for frame in frames], ["TCS", "TCS", None])
        self.assertEqual(frames[-1]["type"], "end")

    def test_a_different_stream_gets_an_error_frame(self) -> None:
        plant, _ = _plant(historical_bars=_four_bars)
        frames = asyncio.run(collect(plant, {"mode": "live"}))
        self.assertEqual(frames[0]["type"], "error")
        self.assertIn("mode", frames[0]["reason"])
        frames = asyncio.run(collect(plant, {"instruments": ["INFY"]}))
        self.assertEqual(frames[0]["type"], "error")
        frames = asyncio.run(collect(plant, {"frequency": "1 minute"}))
        self.assertEqual(frames[0]["type"], "error")

    def test_bad_frames_get_an_error(self) -> None:
        plant, _ = _plant(historical_bars=_four_bars)

        async def scenario() -> dict[str, Any]:
            server = await serve(plant.handle, "127.0.0.1", 0)
            port = server.sockets[0].getsockname()[1]
            try:
                async with connect(f"ws://127.0.0.1:{port}") as socket_:
                    await socket_.send("nope")
                    return dict(json.loads(await socket_.recv()))
            finally:
                server.close()
                await server.wait_closed()

        self.assertEqual(asyncio.run(scenario())["type"], "error")

    def test_a_subscriber_after_the_run_gets_end_at_once(self) -> None:
        plant, _ = _plant(historical_bars=_four_bars)

        async def scenario() -> list[dict[str, Any]]:
            await collect(plant, {})
            return await collect(plant, {})

        frames = asyncio.run(scenario())
        self.assertEqual([frame["type"] for frame in frames], ["end"])

    def test_live_socket_emits_a_tick_and_no_end(self) -> None:
        holder: list[Plant] = []

        async def live(_config: dict[str, Any]) -> Any:
            while not holder[0].subscribers:
                await asyncio.sleep(0.01)
            yield {"instrument": "RELIANCE", "exchange": "NSE", "time": "2024-01-02T10:00:01.000000+05:30", "price": "100.50", "quantity": "2", "volume": "1000"}
            await asyncio.sleep(30)

        plant, _ = _plant("LIVE", live_ticks=live)
        holder.append(plant)

        async def scenario() -> list[dict[str, Any]]:
            plant._ensure_started()
            try:
                return await collect(plant, {"mode": "live"}, count=1)
            finally:
                await plant._shutdown()

        frames = asyncio.run(scenario())
        self.assertEqual(frames[0]["type"], "tick")
        self.assertEqual(frames[0]["price"], "100.50")


class TestPlantServe(unittest.TestCase):
    def test_port_opens_before_the_recording_finishes(self) -> None:
        recording = threading.Event()
        release = threading.Event()

        def historical(_config: dict[str, Any]) -> list[dict[str, str]]:
            recording.set()
            release.wait(2)
            return []

        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        plant, _ = _plant(frequency="1 minute", port=port, historical_bars=historical, values={"RECORD": "1"})

        async def scenario() -> bool:
            task = asyncio.create_task(plant.serve())
            try:
                for _ in range(200):
                    if recording.is_set() or task.done():
                        break
                    await asyncio.sleep(0.01)
                if task.done() and not recording.is_set():
                    task.result()
                self.assertTrue(recording.is_set())
                with socket.create_connection(("127.0.0.1", port), timeout=1):
                    return True
            finally:
                release.set()
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

        self.assertTrue(asyncio.run(scenario()))

    def test_historical_without_recording_waits_for_the_first_subscriber(self) -> None:
        called = threading.Event()

        def historical(_config: dict[str, Any]) -> list[dict[str, str]]:
            called.set()
            return []

        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        plant, _ = _plant(port=port, historical_bars=historical)

        async def scenario() -> None:
            task = asyncio.create_task(plant.serve())
            try:
                await asyncio.sleep(0.3)
                self.assertFalse(called.is_set())
                async with connect(f"ws://127.0.0.1:{port}") as socket_:
                    await socket_.send(json.dumps({"type": "subscribe", "identifier": "a", "config": {}}))
                    frame = json.loads(await asyncio.wait_for(socket_.recv(), 5))
                self.assertEqual(frame["type"], "end")
                self.assertTrue(called.is_set())
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

        asyncio.run(scenario())


class TestPlantStream(unittest.TestCase):
    def test_data_stream_frequency_is_the_minimum_gap(self) -> None:
        plant, _ = _plant(frequency="1 minute", data_stream_frequency=0.1, historical_bars=lambda _c: [bar(1), bar(2)])

        async def scenario() -> float:
            started = time.monotonic()
            await collect(plant, {})
            return time.monotonic() - started

        elapsed = asyncio.run(scenario())
        self.assertGreaterEqual(elapsed, 0.08)
        self.assertLess(elapsed, 2)

    def test_the_stream_does_not_wait_for_the_bar_size(self) -> None:
        plant, _ = _plant(historical_bars=lambda _c: [bar(1), bar(2)], end="20240106")

        async def scenario() -> float:
            started = time.monotonic()
            frames = await collect(plant, {})
            self.assertEqual(len(frames), 3)
            return time.monotonic() - started

        self.assertLess(asyncio.run(scenario()), 1)

    def test_candles_are_pulled_chunk_by_chunk_and_merged_by_time(self) -> None:
        days = {date(2024, 1, 2), date(2024, 3, 5)}
        broker = FakeBroker(days, ("RELIANCE", "TCS"))
        plant, _ = _plant(
            frequency="1 minute",
            instruments=["RELIANCE", "TCS"],
            end="20240501",
            broker=broker,
        )
        frames = asyncio.run(collect(plant, {}))
        spans = sorted({(call[1], call[2]) for call in broker.calls})
        self.assertEqual(
            spans,
            [
                (date(2024, 1, 1), date(2024, 2, 29)),
                (date(2024, 3, 1), date(2024, 4, 29)),
                (date(2024, 4, 30), date(2024, 5, 1)),
            ],
        )
        bars_ = [frame for frame in frames if frame["type"] == "bar"]
        self.assertEqual([(frame["time"][:10], frame["instrument"]) for frame in bars_], [
            ("2024-01-02", "RELIANCE"),
            ("2024-01-02", "TCS"),
            ("2024-03-05", "RELIANCE"),
            ("2024-03-05", "TCS"),
        ])

    def test_shuffle_sends_four_ticks_for_each_bar(self) -> None:
        plant, _ = _plant(
            frequency="1 minute",
            historical_bars=lambda _c: [bar(2), bar(3)],
            values={"TICKS": "SHUFFLE_OHLC", "TICKS_SEED": "3"},
        )
        frames = asyncio.run(collect(plant, {}))
        self.assertEqual([frame["type"] for frame in frames], ["tick"] * 8 + ["end"])
        first = sorted(frame["price"] for frame in frames[:4])
        self.assertEqual(first, ["100.00", "104.00", "105.00", "99.00"])

    def test_a_failing_run_tells_the_subscriber(self) -> None:
        def broken(_config: dict[str, Any]) -> list[dict[str, str]]:
            raise RuntimeError("kite is down")

        plant, _ = _plant(historical_bars=broken)
        frames = asyncio.run(collect(plant, {}))
        self.assertEqual(frames[0]["type"], "error")
        self.assertIn("kite is down", frames[0]["reason"])


class TestPlantBackpressure(unittest.TestCase):
    def test_a_slow_live_subscriber_is_dropped_not_waited_for(self) -> None:
        plant, _ = _plant("LIVE")
        slow = Subscriber(None, None)  # type: ignore[arg-type]
        slow.queue = asyncio.Queue(maxsize=1)
        fast = Subscriber(None, None)  # type: ignore[arg-type]
        plant.subscribers.extend([slow, fast])

        async def scenario() -> None:
            await plant._broadcast("one", "RELIANCE")
            await asyncio.wait_for(plant._broadcast("two", "RELIANCE"), 1)

        asyncio.run(scenario())
        self.assertTrue(slow.closed)
        self.assertIsNone(slow.queue.get_nowait())
        self.assertFalse(fast.closed)
        self.assertEqual([fast.queue.get_nowait(), fast.queue.get_nowait()], ["one", "two"])

    def test_a_slow_historical_subscriber_holds_the_stream(self) -> None:
        plant, _ = _plant()
        slow = Subscriber(None, None)  # type: ignore[arg-type]
        slow.queue = asyncio.Queue(maxsize=1)
        plant.subscribers.append(slow)

        async def scenario() -> bool:
            await plant._broadcast("one", "RELIANCE")
            waiting = asyncio.create_task(plant._broadcast("two", "RELIANCE"))
            await asyncio.sleep(0.1)
            blocked = not waiting.done()
            slow.queue.get_nowait()
            await asyncio.wait_for(waiting, 1)
            return blocked

        self.assertTrue(asyncio.run(scenario()))
        self.assertFalse(slow.closed)

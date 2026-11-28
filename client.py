import asyncio
import contextlib
import logging
import signal
import threading
import time
from collections.abc import AsyncIterator, Callable
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from websockets.asyncio.server import ServerConnection, serve

from core.config import LIVE, REPLAY, SHUFFLE_OHLC, for_subscriber
from services.recorder import BARS, TICKS, Archive, Recorder
from services.shuffle import OhlcShuffler
from services.util import (
    CandleParser,
    DynamicRange,
    Frame,
    FrameError,
    Frequency,
    Row,
    TickParser,
    Window,
    candle_date,
)

Historical = Callable[[dict[str, Any]], list[Row]]
Live = Callable[[dict[str, Any]], AsyncIterator[Row]]
Batch = list[tuple[str, Row]]

_QUEUE = 1000
_WALK_DAYS = 60
_LOG = "tpNseEquity"


class SubscriberBook:
    def __init__(self) -> None:
        self._items: dict[str, dict[str, Any]] = {}

    def remember(self, identifier: str, config: dict[str, Any]) -> None:
        self._items[identifier] = dict(config)

    def get(self, identifier: str) -> dict[str, Any]:
        return self._items[identifier]


class Subscriber:
    """One connection. It only receives the shared stream, optionally narrowed to some instruments."""

    def __init__(self, connection: ServerConnection, instruments: list[str] | None) -> None:
        self.connection = connection
        self.instruments = set(instruments) if instruments is not None else None
        self.queue: asyncio.Queue[str | None] = asyncio.Queue(maxsize=_QUEUE)
        self.closed = False

    def wants(self, instrument: str | None) -> bool:
        return self.instruments is None or instrument in self.instruments

    async def pump(self) -> None:
        while True:
            item = await self.queue.get()
            if item is None:
                return
            await self.connection.send(item)

    def release(self) -> None:
        self.closed = True
        while not self.queue.empty():
            self.queue.get_nowait()


class Plant:
    """One producer runs the single stream chosen by RUN_MODE and every subscriber receives it."""

    def __init__(
        self,
        config: dict[str, Any],
        folder: Path | str,
        broker: Any = None,
        historical_bars: Historical | None = None,
        live_ticks: Live | None = None,
    ) -> None:
        self.config = config
        self.folder = folder
        self.broker = broker
        self.book = SubscriberBook()
        self.historical_bars = historical_bars
        self.live_ticks = live_ticks
        self.run_mode: str = config["run_mode"]
        self.live = self.run_mode == LIVE
        self.frequency = Frequency.parse(config["frequency"])
        self.recorder: Recorder | None = None
        if config.get("record"):
            self.recorder = Recorder(folder, config, TICKS if self.live else BARS)
        self.archive = Archive(folder, config) if self.run_mode == REPLAY else None
        self.shuffler = OhlcShuffler(config.get("seed")) if config.get("ticks") == SHUFFLE_OHLC else None
        self.subscribers: list[Subscriber] = []
        self._producer: asyncio.Task[None] | None = None
        self._finished = False
        self._prepared = False
        self._last: float | None = None
        self._warned: set[str] = set()

    async def serve(self) -> None:
        log = logging.getLogger(_LOG)
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for name in (signal.SIGTERM, signal.SIGINT):
            with contextlib.suppress(NotImplementedError, RuntimeError, ValueError):
                loop.add_signal_handler(name, stop.set)
        self._prepare()
        async with serve(self.handle, self.config["ip"], int(self.config["port"])):
            log.info("listening on %s:%s as %s", self.config["ip"], self.config["port"], self.run_mode)
            if self.shuffler is not None:
                log.info("shuffling OHLC with seed %s", self.shuffler.seed)
            if self.live or self.recorder is not None:
                self._ensure_started()
            try:
                await stop.wait()
            finally:
                await self._shutdown()

    def _prepare(self) -> None:
        if self._prepared:
            return
        self._prepared = True
        if self.recorder is not None:
            self.recorder.register()
            self.recorder.finalize_ready()

    async def _shutdown(self) -> None:
        producer = self._producer
        self._producer = None
        if producer is not None and not producer.done():
            producer.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await producer
        if self.recorder is not None:
            self.recorder.close()

    def _ensure_started(self) -> None:
        if self._producer is None:
            self._prepare()
            self._producer = asyncio.create_task(self._run())

    async def handle(self, connection: ServerConnection) -> None:
        try:
            raw = await connection.recv()
        except Exception:
            return
        if isinstance(raw, bytes):
            raw = raw.decode()
        try:
            message = Frame.parse(raw)
            subset = for_subscriber(self.config, message.config)
        except (FrameError, ValueError, KeyError) as exc:
            await connection.send(Frame.error(str(exc)))
            return
        self.book.remember(message.identifier, {**self.config, "instruments": subset or self.config["instruments"]})
        if self._finished:
            await connection.send(Frame.end())
            return
        subscriber = Subscriber(connection, subset)
        self.subscribers.append(subscriber)
        self._ensure_started()
        pump = asyncio.ensure_future(subscriber.pump())
        gone = asyncio.ensure_future(connection.wait_closed())
        try:
            await asyncio.wait({pump, gone}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in (pump, gone):
                if not task.done():
                    task.cancel()
            await asyncio.gather(pump, gone, return_exceptions=True)
            subscriber.release()
            if subscriber in self.subscribers:
                self.subscribers.remove(subscriber)

    async def _run(self) -> None:
        failure: str | None = None
        try:
            if self.live:
                await self._run_live()
            else:
                await self._run_historical()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logging.getLogger(_LOG).exception("stream failed")
            failure = str(exc) or "stream failed"
        if not self.live:
            self._finished = True
        await self._finish(failure)

    async def _finish(self, failure: str | None) -> None:
        closing = [] if self.live and failure is None else list(self.subscribers)
        for subscriber in closing:
            if subscriber.closed:
                continue
            if failure is not None:
                await self._offer(subscriber, Frame.error(failure))
            elif not self.live:
                await self._offer(subscriber, Frame.end())
            await self._offer(subscriber, None)

    async def _offer(self, subscriber: Subscriber, item: str | None) -> None:
        if self.live:
            try:
                subscriber.queue.put_nowait(item)
            except asyncio.QueueFull:
                self._drop(subscriber)
        else:
            await subscriber.queue.put(item)

    def _drop(self, subscriber: Subscriber) -> None:
        logging.getLogger(_LOG).warning("dropping slow subscriber")
        subscriber.release()
        subscriber.queue.put_nowait(None)

    async def _broadcast(self, frame: str, instrument: str | None) -> None:
        for subscriber in list(self.subscribers):
            if subscriber.closed or not subscriber.wants(instrument):
                continue
            await self._offer(subscriber, frame)

    async def _run_live(self) -> None:
        source = self.live_ticks(self.config) if self.live_ticks is not None else self._live_ticks()
        try:
            async for row in source:
                if self.recorder is not None:
                    self.recorder.add([row])
                await self._broadcast(Frame.tick(row), row.get("instrument"))
        finally:
            if self.recorder is not None:
                self.recorder.flush()

    async def _run_historical(self) -> None:
        if self.historical_bars is not None:
            rows = await asyncio.to_thread(self.historical_bars, self.config)
            interval = self.frequency.interval or "day"
            await self._deliver([(interval, row) for row in rows], recordable=True)
            return
        window = Window.parse(self.config["start"], self.config.get("end"))
        items = self._plan(window)
        pending: asyncio.Task[Batch] | None = None
        try:
            for index, item in enumerate(items):
                current = pending if pending is not None else self._open(item)
                pending = None
                following = items[index + 1] if index + 1 < len(items) else None
                if following is not None and following[0] == "fetch":
                    pending = self._open(following)
                batch = await current
                await self._deliver(batch, recordable=item[0] == "fetch")
        finally:
            if pending is not None:
                pending.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await pending
            if self.recorder is not None:
                self.recorder.finalize_ready()

    def _plan(self, window: Window) -> list[tuple[str, date, date | Path]]:
        """Work items in time order: a recorded file to replay, or a broker range to fetch."""
        step = self.frequency.chunk_days or _WALK_DAYS
        items: list[tuple[str, date, date | Path]] = []
        run_start: date | None = None
        day = window.start
        while day <= window.end:
            path = self.archive.find(day) if self.archive is not None else None
            if path is None:
                if run_start is None:
                    run_start = day
            else:
                if run_start is not None:
                    items.extend(self._fetches(run_start, day - timedelta(days=1), step))
                    run_start = None
                items.append(("file", day, path))
            day += timedelta(days=1)
        if run_start is not None:
            items.extend(self._fetches(run_start, window.end, step))
        return items

    @staticmethod
    def _fetches(start: date, end: date, step: int) -> list[tuple[str, date, date | Path]]:
        found: list[tuple[str, date, date | Path]] = []
        cursor = start
        while cursor <= end:
            stop = min(cursor + timedelta(days=step - 1), end)
            found.append(("fetch", cursor, stop))
            cursor = stop + timedelta(days=1)
        return found

    def _open(self, item: tuple[str, date, date | Path]) -> asyncio.Task[Batch]:
        kind, first, second = item
        if kind == "file":
            assert isinstance(second, Path)
            return asyncio.ensure_future(asyncio.to_thread(self._read, second))
        assert isinstance(second, date)
        return asyncio.ensure_future(asyncio.to_thread(self._fetch, first, second))

    @staticmethod
    def _read(path: Path) -> Batch:
        return [("file", row) for row in Archive.read(path)]

    def _fetch(self, start: date, end: date) -> Batch:
        parser = CandleParser()
        exchange = self.config["exchange"]
        batch: Batch = []
        for symbol in self.config["instruments"]:
            token = self.broker.token_for(symbol)
            if self.frequency.dynamic:
                groups = [
                    (interval, candles)
                    for interval, candles in DynamicRange().iter_windows(self.broker, token, start, end)
                ]
            else:
                assert self.frequency.interval is not None
                groups = [(self.frequency.interval, self.broker.chunk(token, self.frequency.interval, start, end))]
            for interval, candles in groups:
                for candle in candles:
                    if start <= candle_date(candle) <= end:
                        batch.append((interval, parser.bar(candle, symbol, exchange)))
        batch.sort(key=lambda entry: (str(entry[1]["time"]), str(entry[1]["instrument"])))
        return batch

    async def _deliver(self, batch: Batch, *, recordable: bool) -> None:
        if recordable and self.recorder is not None:
            self._record(batch)
        for interval, row in batch:
            frames = self._frames(interval, row)
            for frame in frames:
                self._last = await _pace(self.config, self._last)
                await self._broadcast(frame, row.get("instrument"))

    def _record(self, batch: Batch) -> None:
        assert self.recorder is not None
        rows = [row for interval, row in batch if Frequency.is_intraday(interval)]
        if len(rows) < len(batch) and "day" not in self._warned:
            self._warned.add("day")
            logging.getLogger(_LOG).warning("daily bars are streamed but not recorded")
        self.recorder.add(rows)
        self.recorder.finalize_ready()

    def _frames(self, interval: str, row: Row) -> list[str]:
        if interval == "file":
            return [Frame.tick(row) if "price" in row else Frame.bar(row)]
        if self.shuffler is not None:
            return [Frame.tick(tick) for tick in self.shuffler.ticks(row, interval)]
        return [Frame.bar(row)]

    async def _live_ticks(self) -> AsyncIterator[Row]:
        names: dict[int, str] = {}
        tokens: list[int] = []
        for symbol in self.config["instruments"]:
            token = self.broker.token_for(symbol)
            names[token] = symbol
            tokens.append(token)
        parser = TickParser()
        loop = asyncio.get_running_loop()
        pending: asyncio.Queue[dict[str, Any]] = asyncio.Queue()

        def pump() -> None:
            for tick in self.broker.stream(tokens):
                loop.call_soon_threadsafe(pending.put_nowait, tick)

        threading.Thread(target=pump, daemon=True).start()
        while True:
            tick = await pending.get()
            symbol = names.get(tick.get("instrument_token", 0), self.config["instruments"][0])
            yield parser.row(tick, symbol, self.config["exchange"])


def _stream_gap(config: dict[str, Any]) -> float:
    raw = config.get("data_stream_frequency", 0)
    if raw in (None, ""):
        raw = 0
    gap = float(raw)
    if gap < 0:
        raise ValueError("data_stream_frequency must be >= 0")
    return gap


async def _pace(config: dict[str, Any], last: float | None) -> float:
    gap = _stream_gap(config)
    if last is not None and gap > 0:
        remain = gap - (time.monotonic() - last)
        if remain > 0:
            await asyncio.sleep(remain)
    return time.monotonic()


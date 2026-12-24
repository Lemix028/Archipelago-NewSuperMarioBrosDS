"""Combine a course's Nitro music events with a different audible sequence."""

from __future__ import annotations

import struct
from dataclasses import dataclass
from fractions import Fraction


_TEMPO = 0xE1
_SET_VARIABLE = 0xB0
_END = 0xFF


@dataclass(frozen=True)
class _Event:
    tick: int
    command: bytes
    note_length: int = 0


@dataclass(frozen=True)
class _Track:
    events: tuple[_Event, ...]
    duration: int
    loop_index: int | None
    loop_tick: int


def _read_vlq(data: bytes, start: int) -> tuple[int, int]:
    value = 0
    for pos in range(start, start + 4):
        byte = data[pos]
        value = (value << 7) | (byte & 0x7F)
        if byte < 0x80:
            return value, pos + 1
    raise ValueError("Invalid Nitro sequence duration.")


def _vlq(value: int) -> bytes:
    encoded = bytearray([value & 0x7F])
    while value >= 0x80:
        value >>= 7
        encoded.append((value & 0x7F) | 0x80)
    return bytes(reversed(encoded))


def _read_track(data: bytes, pos: int) -> _Track:
    events: list[_Event] = []
    visited: dict[tuple[int, tuple[int, ...]], tuple[int, int]] = {}
    returns: tuple[int, ...] = ()
    tick = 0
    note_wait = True
    while len(visited) <= 4 * len(data):
        location = (pos, returns)
        if location in visited:
            loop_index, loop_tick = visited[location]
            if loop_tick == tick:
                raise ValueError("Nitro sequence contains a zero-duration loop.")
            return _Track(tuple(events), tick, loop_index, loop_tick)
        visited[location] = (len(events), tick)
        op = data[pos]
        if op < 0x80:
            length, end = _read_vlq(data, pos + 2)
            events.append(_Event(tick, data[pos:pos + 2], length))
            if note_wait:
                tick += length
        elif op == 0x80:
            wait, end = _read_vlq(data, pos + 1)
            tick += wait
        elif op == 0x81:
            _, end = _read_vlq(data, pos + 1)
            events.append(_Event(tick, data[pos:end]))
        elif op in (0x94, 0x95):
            if op == 0x95:
                returns += (pos + 4,)
            end = int.from_bytes(data[pos + 1:pos + 4], "little")
        elif op == 0xFD:
            end, returns = returns[-1], returns[:-1]
        elif op == _END:
            return _Track(tuple(events), tick, None, tick)
        elif op == 0xC7:
            note_wait = bool(data[pos + 1])
            end = pos + 2
        elif op in (_SET_VARIABLE, _TEMPO) or 0xC0 <= op <= 0xD5:
            size = {_SET_VARIABLE: 4, _TEMPO: 3}.get(op, 2)
            end = pos + size
            events.append(_Event(tick, data[pos:end]))
        else:
            raise ValueError(f"Unsupported Nitro sequence command {op:#04x}.")
        pos = end
    raise ValueError("Nitro sequence control flow exceeds the supported bounds.")


def read_music_sequence(sequence: bytes) -> tuple[_Track, ...]:
    if sequence[:4] != b"SSEQ" or sequence[16:20] != b"DATA":
        raise ValueError("Expected a Nitro SSEQ music file.")
    data_start = struct.unpack_from("<I", sequence, 24)[0]
    data = sequence[data_start:]
    pos = 3 if data[0] == 0xFE else 0
    starts = []
    while data[pos] == 0x93:
        starts.append(int.from_bytes(data[pos + 2:pos + 5], "little"))
        pos += 5
    return tuple(_read_track(data, start) for start in (pos, *starts))


def has_music_events(tracks: tuple[_Track, ...]) -> bool:
    return any(event.command[0] == _SET_VARIABLE for track in tracks for event in track.events)


def music_programs(tracks: tuple[_Track, ...]) -> set[int]:
    return {
        _read_vlq(event.command, 1)[0] & 0x7F
        for track in tracks for event in track.events if event.command[0] == 0x81
    }


@dataclass(frozen=True)
class _Clock:
    # Each entry records the tick, elapsed time (in units of 60/48 seconds) and BPM.
    changes: tuple[tuple[int, Fraction, int], ...]

    @classmethod
    def from_tracks(cls, tracks: tuple[_Track, ...]) -> _Clock:
        tempos = sorted(
            (event.tick, int.from_bytes(event.command[1:], "little"))
            for track in tracks for event in track.events if event.command[0] == _TEMPO
        )
        changes = [(0, Fraction(0), 120)]
        for tick, tempo in tempos:
            previous_tick, elapsed, previous_tempo = changes[-1]
            changes.append((tick, elapsed + Fraction(tick - previous_tick, previous_tempo), tempo))
        return cls(tuple(changes))

    def elapsed(self, tick: int) -> Fraction:
        start, time, tempo = next(change for change in reversed(self.changes) if change[0] <= tick)
        return time + Fraction(tick - start, tempo)

    def tick_at(self, elapsed: Fraction) -> int:
        tick, start, tempo = next(change for change in reversed(self.changes) if change[1] <= elapsed)
        return tick + round((elapsed - start) * tempo)


def _rest(duration: int) -> bytes:
    return b"\x80" + _vlq(duration) if duration else b""


def _write_track(
    track: _Track, commands: frozenset[int], address: int,
    source_clock: _Clock, output_clock: _Clock, *, control: bool, keep_cues: bool,
) -> bytes:
    """Keep control ticks exact and quantize only the audible part to those ticks."""
    data = bytearray() if control else bytearray(b"\xc7\x00")
    cursor = 0
    loop_address = 0
    index = track.loop_index
    events = track.events
    offset = 0
    end = track.duration
    def to_tick(tick: int) -> int:
        return tick if control else output_clock.tick_at(source_clock.elapsed(tick))

    if index is not None and not control:
        # Desert changes tempo during its intro. Use the steady tempo for
        # the repeating part, after both sequences have reached it.
        period = track.duration - track.loop_tick
        steady_from = max(source_clock.changes[-1][1], output_clock.changes[-1][1])
        while source_clock.elapsed(track.loop_tick + offset) < steady_from:
            offset += period
        repeats = offset // period
        events += tuple(
            _Event(event.tick + repeat * period, event.command, event.note_length)
            for repeat in range(1, repeats + 1) for event in track.events[index:]
        )
        index += repeats * (len(track.events) - index)
        end += offset
    loop_start = track.loop_tick + offset
    loop_start_tick = to_tick(loop_start)
    end_tick = to_tick(end)
    if index is not None and not control:
        # Quantize a loop's length separately so tracks with the same period
        # stay aligned even when their first loop starts at different ticks.
        period_scale = Fraction(output_clock.changes[-1][2], source_clock.changes[-1][2])
        end_tick = loop_start_tick + max(1, round((end - loop_start) * period_scale))
    for event_index, event in enumerate(events):
        if event_index == index:
            data.extend(_rest(loop_start_tick - cursor))
            cursor = loop_start_tick
            loop_address = address + len(data)
        op = event.command[0]
        if (op in commands) != control or (op == _SET_VARIABLE and not keep_cues):
            continue
        tick = min(end_tick, to_tick(event.tick))
        data.extend(_rest(tick - cursor))
        data.extend(event.command)
        cursor = tick
        if event.command[0] < 0x80:
            note_end = to_tick(event.tick + event.note_length)
            data.extend(_vlq(max(1, note_end - tick)))
    if index == len(events):
        data.extend(_rest(loop_start_tick - cursor))
        cursor = loop_start_tick
        loop_address = address + len(data)
    data.extend(_rest(end_tick - cursor))
    if index is not None:
        data.extend(b"\x94" + loop_address.to_bytes(3, "little"))
    else:
        data.append(_END)
    return bytes(data)


def combine_music_sequences(
    original: tuple[_Track, ...], replacement: tuple[_Track, ...], *, keep_cues: bool,
) -> bytes:
    """Use the original tempo and variable writes, with the replacement's notes."""
    commands = frozenset({_TEMPO, _SET_VARIABLE})
    control_commands = commands if keep_cues else frozenset({_TEMPO})
    rhythm = original if keep_cues else replacement
    control = tuple(
        track for track in rhythm if any(event.command[0] in control_commands for event in track.events)
    )
    audible = tuple(
        track for track in replacement if any(
            event.command[0] < 0x80 or event.command[0] == 0xC2 for event in track.events
        )
    )
    tracks = (*control, *audible)
    if not 1 <= len(tracks) <= 16:
        raise ValueError("Combined music exceeds Nitro's 16-track sequence limit.")

    clock = _Clock.from_tracks(rhythm)
    replacement_clock = _Clock.from_tracks(replacement)
    data = bytearray(b"\xfe" + ((1 << len(tracks)) - 1).to_bytes(2, "little"))
    data.extend(b"\0" * (5 * (len(tracks) - 1)))
    for index, track in enumerate(tracks):
        address = len(data)
        if index:
            struct.pack_into("<BB", data, 3 + (index - 1) * 5, 0x93, index)
            data[5 + (index - 1) * 5:8 + (index - 1) * 5] = address.to_bytes(3, "little")
        data.extend(_write_track(
            track, commands, address, replacement_clock, clock, control=index < len(control),
            keep_cues=keep_cues,
        ))
    return struct.pack("<4sHHIHH4sII", b"SSEQ", 0xFEFF, 0x100, len(data) + 28,
                       16, 1, b"DATA", len(data) + 12, 28) + data

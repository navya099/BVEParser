from dataclasses import dataclass


@dataclass
class Switch:
    """.Switch / .SwitchT 선언. 운행 경로를 정할 때만 쓴다."""
    TrackPosition: float
    FirstTrack: int
    SecondTrack: int
    Trailing: bool = False

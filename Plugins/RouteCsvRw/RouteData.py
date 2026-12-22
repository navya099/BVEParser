from .ObjectDictionary import BackgroundDictionary
from .Structures.Block import Block
from .Structures.Route.Rail import Rail
from Plugins.RouteCsvRw.Structures.StructureData import StructureData
from OpenBveApi.Routes.TrackElement import TrackElement
from .Structures.Route.RailCycle import RailCycle
from OpenBveApi.Math.Vectors.Vector2 import Vector2
from OpenBveApi.Math.Vectors.Vector3 import Vector3
from dataclasses import fields

import copy


_TRACK_FIELDS = frozenset(f.name for f in fields(TrackElement))
_VECTOR_FIELDS = ('WorldPosition', 'WorldDirection', 'WorldUp', 'WorldSide')
_SCALAR_TYPES = (bool, int, float, str, type(None))


def clone_track_state(state):
    """Fast independent copy for ordinary empty-event track states.

    Preserve deepcopy semantics for extensions, custom types and aliases.
    """
    if type(state) is not TrackElement or state.__dict__.keys() != _TRACK_FIELDS:
        return copy.deepcopy(state)
    vectors = [getattr(state, name) for name in _VECTOR_FIELDS]
    if (type(state.Events) is not list or state.Events or
            len({id(v) for v in vectors}) != len(vectors) or
            any(type(v) is not Vector3 or v.__dict__.keys() != {'x','y','z'} or
                any(type(x) not in _SCALAR_TYPES for x in vars(v).values()) for v in vectors) or
            any(type(v) not in _SCALAR_TYPES for k,v in vars(state).items()
                if k not in _VECTOR_FIELDS and k != 'Events')):
        return copy.deepcopy(state)
    clone = copy.copy(state)
    for name, vector in zip(_VECTOR_FIELDS, vectors):
        setattr(clone, name, vector.clone())
    clone.Events = []
    return clone


def clone_rail_offset(vector):
    if type(vector) is Vector2 and len(vector.__dict__) == 2:
        x, y = vector.x, vector.y
        if type(x) in (float, int) and type(y) in (float, int):
            return Vector2(x, y)
    if (type(vector) is Vector2 and vars(vector).keys() == {'x','y'}
            and all(type(v) in _SCALAR_TYPES for v in vars(vector).values())):
        return vector.clone()
    return copy.deepcopy(vector)


class RouteData:
    def __init__(self, preview_only):
        self.TrackPosition: float = 0.0
        self.BlockInterval: float = 25.0
        self.UnitOfSpeed: float = 0.0
        self.SignedCant: bool = False
        self.FogTransitionMode: bool = False
        self.Structure: StructureData = StructureData()
        self.Signals: 'SignalDictionary' = None
        self.CompatibilitySignals: list['CompatibilitySignalObject'] = []
        self.TimetableDaytime: list['Texture'] = []
        self.TimetableNighttime: list['Texture'] = []
        self.Backgrounds: 'BackgroundDictionary' = None
        self.SignalSpeeds: list[float] = []
        self.Blocks: list[Block] = []
        self.Markers: 'Marker' = None
        self.RequestStops: list['StopRequest'] = []
        self.FirstUsedBlock: int = -1
        self.SourceCommands: list[str] = []
        self.SourceIsRW: bool = False
        self.SourceUnits: tuple = (1.0,)
        self.ValueBasedSections: bool = False
        self.TurnUsed: bool = False
        self.line_ending_fix: bool = False
        self.ignore_pitch_roll: bool = False
        self.SwitchUsed: bool = False
        self.ScriptedTrainFiles: list[str] = []
        self.RailKeys: dict[str, int] = {}
        # Blocks[0]을 추가하고 설정하는 코드
        self.Blocks.append(Block(preview_only))
        self.Blocks[0].Rails[0] = Rail(2.0, 1.0, RailStarted=True)
        self.Blocks[0].RailType = []
        self.Blocks[0].CurrentTrackState = TrackElement(StartingTrackPosition=0.0)
        self.Blocks[0].RailCycles = [RailCycle()]
        self.Blocks[0].RailCycles[0].RailCycleIndex = -1

    def create_missing_blocks(self, toindex: int, preview_only: bool):
        if toindex >= len(self.Blocks):
            for i in range(len(self.Blocks), toindex + 1):
                self.Blocks.append(Block(preview_only, track_state=clone_track_state(self.Blocks[i - 1].CurrentTrackState)))
                if not preview_only:
                    self.Blocks[i].Background = -1  # 이 블록에서 배경이 바뀌지 않음
                    self.Blocks[i].Cycle = self.Blocks[i - 1].Cycle
                    self.Blocks[i].Height = float('nan')
                self.Blocks[i].RailCycles = self.Blocks[i - 1].RailCycles
                self.Blocks[i].RailType = [0] * len(self.Blocks[i - 1].RailType)
                if not preview_only:
                    for j in range(len(self.Blocks[i].RailType)):
                        rc = -1
                        if len(self.Blocks[i].RailCycles) > j:
                            rc = self.Blocks[i].RailCycles[j].RailCycleIndex
                        if rc != -1 and len(self.Structure.RailCycles) > rc and \
                            len(self.Structure.RailCycles[rc]) > 1:
                            cc = self.Blocks[i].RailCycles[j].CurrentCycle
                            if cc == len(self.Structure.RailCycles[rc]) - 1:
                                self.Blocks[i].RailType[j] = self.Structure.RailCycles[rc][0]
                                self.Blocks[i].RailCycles[j].CurrentCycle = 0
                            else:
                                cc += 1
                                self.Blocks[i].RailType[j] = self.Structure.RailCycles[rc][cc]
                                self.Blocks[i].RailCycles[j].CurrentCycle += 1
                        else:
                            self.Blocks[i].RailType[j] = self.Blocks[i - 1].RailType[j]

                for key, previous_rail in self.Blocks[i - 1].Rails.items():

                    rail = Rail(previous_rail.Accuracy,
                                previous_rail.AdhesionMultiplier,
                                RailStarted=previous_rail.RailStarted,
                                RailStart=clone_rail_offset(previous_rail.RailStart),
                                RailStartRefreshed=False,
                                RailEnded=False,
                                RailEnd=clone_rail_offset(previous_rail.RailStart),
                                IsDriveable=previous_rail.IsDriveable
                                )
                    self.Blocks[i].Rails[key] = rail
                if not preview_only:
                    self.Blocks[i].RailWall = {}
                    for key, wall in self.Blocks[i - 1].RailWall.items():
                        if wall is None or not wall.exists:
                            continue
                        self.Blocks[i].RailWall[key] = wall.clone()

                    self.Blocks[i].RailDike = {}
                    for key, dike in self.Blocks[i - 1].RailDike.items():
                        if dike is None or not dike.exists:
                            continue
                        self.Blocks[i].RailDike[key] = dike.clone()

                    self.Blocks[i].RailPole = {
                        key: copy.copy(pole) for key, pole in self.Blocks[i - 1].RailPole.items()}

                self.Blocks[i].Pitch = self.Blocks[i - 1].Pitch

                self.Blocks[i].Turn = 0.0



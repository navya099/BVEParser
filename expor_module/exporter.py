import os
import csv
import json
import tempfile
from dataclasses import asdict
import math
from pathlib import Path

from OpenBveApi.Math.Vectors.Vector3 import Vector3
from Plugins.RouteCsvRw.RouteData import RouteData
from RouteManager2.CurrentRoute import CurrentRoute
from utils.util import Util
from .dxf_exporter import DXFManger
from .helper import (calculate_world_position, get_object_name, rail_drawn,
                     to_export_xyz, track_transformation, horizontal_direction,
                     index_track_elements)
from .landxml_exporter import LandXMLExporter
from .schemas import AlignmentRecord, StructureRecord

class BVEExporter:
    def __init__(self, output_dir: str = ''):
        # output_dir이 없으면 OS별 임시 폴더(Windows: Temp, Linux: /tmp) 하위에 생성
        if not output_dir or not output_dir.strip():
            output_dir = str(Path(tempfile.gettempdir()) / "BVEExporter_output")
        self.output_dir = output_dir
        os.makedirs(self.output_dir, exist_ok=True)

    def extract_and_save(self, data: RouteData, current_route: CurrentRoute) -> bool:
        """
        apply_route_data 완료 후 RouteData에서 데이터를 추출하여 저장합니다.
        """
        try:
            # 선형 순회
            alignments = self.extract_alignment(current_route)

            # 2. 구조물 추출
            structures = self.extract_structure(data, current_route)

            # 파일 덤프 실행
            self.export_route_data(current_route, data)
            self._save_csv(alignments, "alignment.csv")
            self._save_json(structures, "structures.json")
            #LANDXML 추출
            LandXMLExporter.extract_and_save(alignments, self.output_dir)
            #dxf 추출
            dxfmgr = DXFManger()
            dxfmgr.create_dxf(alignments, output_dir=self.output_dir, filename="alignment.dxf")
            print(f"데이터 추출 완료! 저장 위치: {self.output_dir}")
            return True
        except Exception as e:
            print(f"데이터 추출 예외 발생!\n {e}")
            return False

    def extract_alignment(self, current_route: CurrentRoute):
        """Extract main-track records without copying the read-only track list."""
        alignments = []
        last_station = -1.0
        for elem in current_route.Tracks[0].Elements:
            if not elem:
                raise AttributeError("선형 데이터가 비어있습니다.")
            station = elem.StartingTrackPosition
            # Preserve the existing uninitialized-padding cutoff.
            if last_station >= 0 and station <= last_station:
                break
            last_station = station
            alignments.append(AlignmentRecord(
                station,
                *to_export_xyz(elem.WorldPosition),
                *to_export_xyz(elem.WorldDirection),
                *to_export_xyz(elem.WorldSide),
                *to_export_xyz(elem.WorldUp),
                curve_cant=getattr(elem, 'CurveCant', 0.0),
                pitch=getattr(elem, 'Pitch', 0.0),
                radius=getattr(elem, 'CurveRadius', 0.0),
            ))
        return alignments

    def extract_structure(self, data: RouteData, current_route: CurrentRoute):
        structures = []
        block_interval = getattr(data, 'BlockInterval', 25.0)  # 기본 블록 간격 (보통 25m)

        track_by_station = index_track_elements(current_route.Tracks[0].Elements)

        # 블록 순회 (인덱스와 함께 가져옴)
        for i, block in enumerate(data.Blocks):
            starting_distance = i * block_interval

            # 1. 해당 측점에 일치하는 트랙 엘리먼트 안전하게 찾기
            track_element = track_by_station.get(starting_distance)

            if not track_element:
                continue  # 일치하는 트랙 정보가 없으면 스킵

            # 2. 벽체(RailWall) 데이터 추출 및 월드 좌표 계산
            if hasattr(block, 'RailWall') and block.RailWall:
                for rail_key, wall_data in block.RailWall.items():
                    if not wall_data.exists:
                        continue
                    index = wall_data.object_type
                    # 헬퍼 함수를 통한 3D 월드 좌표 산출(world_pos =Vector3)
                    world_pos = calculate_world_position(
                        origin_coord=track_element.WorldPosition,
                        track_position=track_element.StartingTrackPosition,
                        starting_distance=0.0, #wall , dike 등 오브젝트는 항상 25 고정
                        world_side=track_element.WorldSide,
                        world_up=track_element.WorldUp,
                        world_direction=track_element.WorldDirection
                    )

                    # 3. 레일 인덱스를 배제하고 순수 월드 좌표 기반 레코드로 적재
                    x, y, z = to_export_xyz(world_pos)
                    structures.append(StructureRecord(
                        starting_distance=starting_distance,
                        category="wall",
                        rail_key=rail_key,
                        object_name=get_object_name(index, data.Structure.WallL),
                        x=x, y=y, z=z
                    ))

        return structures

    def _save_csv(self, records, filename):
        if not records:
            return
        path = os.path.join(self.output_dir, filename)
        fields = list(asdict(records[0]).keys())
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            for r in records:
                writer.writerow(asdict(r))

    def _save_json(self, records, filename):
        path = os.path.join(self.output_dir, filename)
        data_list = [asdict(r) for r in records]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data_list, f, ensure_ascii=False, indent=4)


    def export_route_data(self, current_route, data):
        """
        원본 apply_route_data() 실행 완료 후,
        current_route와 data 객체에서 선형/레일/시설물 데이터를 추출하여 저장합니다.
        """

        rail_info = []
        form_info = []
        stacoordinates = []
        freeobjcoordinates = []
        bvedatas = ["측점,X,Y,Z,Bearing,Radius,Cant,Pitch,height"]
        curve_info = []
        pitch_info = []
        coordinates = []

        first_block = max(0, data.FirstUsedBlock)
        track0_elements = current_route.Tracks[0].Elements

        for i in range(first_block, len(data.Blocks)):
            n = i - first_block
            if n >= len(track0_elements):
                break

            block = data.Blocks[i]
            elem0 = track0_elements[n]
            pos = elem0.WorldPosition
            starting_distance = i * data.BlockInterval
            ending_distance = starting_distance + data.BlockInterval

            # 1. 기본 좌표 / 구배 / 곡선 / 선형 데이터
            x, y, z = to_export_xyz(pos)
            coordinates.append(f"{x}, {y}, {z}")
            pitch_info.append(f"{starting_distance},{block.Pitch}")
            curve_info.append(f"{starting_distance},{elem0.CurveRadius},{elem0.CurveCant}")

            # WorldDirection에서 평면 방향(dx, dz) 추출
            dir_x, dir_z = horizontal_direction(elem0.WorldDirection)
            bearing = math.atan2(dir_z, dir_x)

            bvedatas.append(
                f"{starting_distance},{x},{y},{z},"
                f"{bearing},{elem0.CurveRadius},{elem0.CurveCant},{block.Pitch},{block.Height}"
            )

            # 2. 역 좌표
            if block.Station >= 0:
                station_name = current_route.Stations[block.Station].Name
                stacoordinates.append(f"{starting_distance},{x},{y},{station_name}")

            # 3. 승강장 (.Form)
            for f in getattr(block, 'Forms', None) or []:
                r1 = f.primary_rail
                r2 = f.secondary_rail
                roof = f.roof_type
                form = f.form_type
                form_info.append(f"{starting_distance},{r1},{r2},{roof},{form}")

            # 4. 레일별 정보 및 FreeObj
            for rail_key, rail in block.Rails.items():
                rail_elem = elem0 if rail_key == 0 else current_route.Tracks[rail_key].Elements[n]
                rail_pos = rail_elem.WorldPosition
                visible = 1 if rail_key == 0 or rail.RailStarted else 0
                out = rail_pos
                if not visible:
                    ex, ey = rail.RailEnd.x, rail.RailEnd.y
                    out = pos + Vector3(dir_z * ex, ey, -dir_x * ex)

                rail_info.append((starting_distance, rail_key, *to_export_xyz(out), visible,
                                  rail_drawn(data, block, rail_key)))
                rail_trans = track_transformation(rail_elem)

                # 5. FreeObj 좌표 재계산
                if rail_key in block.RailFreeObj:
                    for free_obj in block.RailFreeObj[rail_key]:
                        worldposition, obj_path = free_obj.CreateRailAligned(
                            data.Structure.FreeObjects,
                            rail_pos.clone(),
                            rail_trans,
                            starting_distance,
                            ending_distance,
                        )
                        name = Path(obj_path).name.rsplit(".", 1)[0]
                        fx, fy, fz = to_export_xyz(worldposition)
                        freeobjcoordinates.append(
                            f"{free_obj.TrackPosition},{rail_key},{free_obj.Type},{name},"
                            f"{fx},{fy},{fz}"
                        )

        # 6. 파일 저장
        rail_info.sort(key=lambda r: (r[0], r[1]))
        rail_lines = [f"{s},{rk},{x},{y},{z},{v},{d}" for s, rk, x, y, z, v, d in rail_info]

        files = {
            "rail_info.txt": rail_lines,
            "form_info.txt": form_info,
            "curve_info.txt": curve_info,
            "pitch_info.txt": pitch_info,
            "bve_coordinates.txt": coordinates,
            "bve_stationcoordinates.txt": stacoordinates,
            "bve_freeobjcoordinates.txt": freeobjcoordinates,
            "bve_alignment.txt": bvedatas,
        }

        for fname, lines in files.items():
            Util.write_all_lines(os.path.join(self.output_dir, fname), lines)
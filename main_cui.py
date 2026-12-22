"""Console entry point: load and export without Tkinter."""
import argparse
from RouteLoader import RouteLoader, join_routes


def console_progress(percent):
    print(f"\r진행률: {percent:3d}%", end="", flush=True)


def clean_path(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        return value[1:-1]
    return value


def join(args):
    try:
        output_dir = clean_path(args.output if args.output is not None else input("데이터 저장 폴더를 입력하세요: "))
        if not output_dir:
            print("저장 취소")
            return 2
        success, error, warnings = join_routes(clean_path(args.join), output_dir, encoding=args.encoding,
                                               progress_callback=console_progress)
    except (KeyboardInterrupt, EOFError):
        print("\n작업 중단")
        return 130
    print()
    if not success:
        print(f"루트 결합 실패: {error}")
        return 1
    for warning in warnings:
        print(f"경고: {warning}")
    print(f"루트 결합 성공!\n저장 경로: {output_dir}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="BVE Parser - CUI")
    parser.add_argument("route", nargs="?", help="루트 CSV/RW 파일 경로")
    parser.add_argument("-o", "--output", help="데이터 저장 폴더")
    parser.add_argument("--load-only", action="store_true", help="추출 없이 파싱만 실행")
    parser.add_argument("--dxf-detail", action="store_true", help="상세 평면 및 종단 DXF 추가 출력")
    parser.add_argument("--reverse", action="store_true", help="역방향 루트 route_reversed.csv 추가 출력")
    parser.add_argument("--reverse-path", metavar="경로",
                        help="역방향 열차가 달릴 선로. 정방향 '측점:레일,...', 경로 파일, 또는 route(루트의 .Switch 사용)")
    parser.add_argument("--path", metavar="경로", dest="forward_path",
                        help="정방향 열차가 달릴 선로 (형식은 --reverse-path 와 같음). route_rerouted.csv 추가 출력")
    parser.add_argument("--join", metavar="결합파일",
                        help="여러 루트를 이어 route_joined.csv 를 만든다. 한 줄에 '루트 파일;시작;끝;주행 선로;역방향'")
    parser.add_argument("--preview", action="store_true", help="구조물 없이 선형만 읽기")
    parser.add_argument("--encoding", help="루트 인코딩 직접 지정 (예: cp949, cp932, utf-8)")
    args = parser.parse_args(argv)
    if args.load_only and (args.output is not None or args.dxf_detail or args.reverse or args.reverse_path
                           or args.forward_path):
        parser.error("--load-only와 출력 옵션은 함께 사용할 수 없습니다.")
    if (args.reverse or args.reverse_path) and args.preview:
        parser.error("--reverse와 --preview는 함께 사용할 수 없습니다.")
    if args.forward_path and args.preview:
        parser.error("--path와 --preview는 함께 사용할 수 없습니다.")
    if args.join and (args.route or args.load_only or args.dxf_detail or args.reverse or args.reverse_path
                      or args.forward_path or args.preview):
        parser.error("--join은 -o, --encoding 하고만 함께 사용할 수 있습니다. 결합한 루트를 다시 열어 쓰세요.")
    if args.join:
        return join(args)
    loader = None
    try:
        path = clean_path(args.route if args.route is not None else input("루트 파일 경로를 입력하세요: "))
        if not path:
            print("파일 선택 취소")
            return 2
        options = {key: value for key, value in (
            ("encoding", args.encoding), ("reverse", args.reverse),
            ("reverse_path", args.reverse_path), ("forward_path", args.forward_path),
            ("preview_only", args.preview)) if value}
        loader = RouteLoader(path, **options)
        success, error = loader.load(progress_callback=console_progress)
        print()
        if not success:
            print(f"루트 로딩 실패: {error}")
            return 1
        print("루트 로딩 성공!")
        missing = getattr(loader, "warnings", [])
        if missing:
            print(f"경고: $Include 파일 {len(missing)}개를 찾지 못해 해당 내용이 결과에서 빠집니다.")
            for warning in missing:
                print(f"  - {warning}")
        if args.load_only:
            return 0
        output_dir = clean_path(args.output if args.output is not None else input("데이터 저장 폴더를 입력하세요: "))
        if not output_dir:
            print("저장 취소")
            return 2
        print("데이터 추출 중...")
        success, error = (loader.export(output_dir, dxf_detail=True)
                          if args.dxf_detail else loader.export(output_dir))
        if not success:
            print(f"데이터 추출 실패: {error}")
            return 1
        for name, attribute in (("정방향", "forward_warnings"), ("역방향", "reverse_warnings")):
            for warning in getattr(loader, attribute, []):
                print(f"경고({name}): {warning}")
        print(f"루트 로딩 및 추출 성공!\n저장 경로: {output_dir}")
        return 0
    except (KeyboardInterrupt, EOFError):
        print("\n작업 중단")
        return 130
    except Exception as ex:
        print(f"\n오류: {ex}")
        return 1
    finally:
        if loader is not None:
            loader.close()


if __name__ == "__main__":
    raise SystemExit(main())

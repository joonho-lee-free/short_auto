"""CLI: uv run python -m app.production.case_template <프로젝트 폴더> [init <종류> | preview | render]"""
import json
import sys
from pathlib import Path

from . import TEMPLATES, init_spec
from .build import run

if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__ + "\n종류: " + ", ".join(p.stem for p in TEMPLATES.glob("*.json")))
    proj, step = Path(sys.argv[1]).resolve(), sys.argv[2]
    if step == "init":
        try:
            dst = init_spec(proj, sys.argv[3])
        except (ValueError, FileExistsError) as exc:
            sys.exit(str(exc))
        print(f"{dst} 를 채우고 preview → render 하세요. 원본은 case/src/ 에 넣기")
    else:
        print(json.dumps(run(proj, step), ensure_ascii=False, indent=1))

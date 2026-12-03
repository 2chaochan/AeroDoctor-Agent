"""AeroDoctor 工程入口：当前仅提供资源就绪检查。"""
from pathlib import Path
import argparse
import json

ROOT = Path(__file__).resolve().parent

def main() -> int:
    parser = argparse.ArgumentParser(description="AeroDoctor 工作区；诊断流程尚未实现")
    parser.add_argument("--check", action="store_true", help="检查本地资源与骨架文件")
    args = parser.parse_args()
    if not args.check:
        parser.print_help()
        return 0
    resources = json.loads((ROOT / "config/resources.json").read_text(encoding="utf-8"))
    path_keys = ["maintnet", "ngafid_header", "ngafid_stats", "ngafid_flight_data",
                 "manual_rag_text", "manual_pages", "manual_chapters", "embedding_model",
                 "qwen_gguf", "vision_projector", "processed", "vector_store"]
    required = [resources[key] for key in path_keys]
    required += ["models/bge-m3/pytorch_model.bin", "models/bge-m3/config.json",
                 "models/bge-m3/tokenizer.json", "models/bge-m3/1_Pooling/config.json"]
    missing = []
    for name in required:
        present = (ROOT / name).exists()
        print(f"{'OK' if present else 'MISSING'}  {name}")
        if not present:
            missing.append(name)
    print("Resource check passed; diagnostic workflow is not implemented." if not missing
          else f"Resource check failed: {len(missing)} missing paths.")
    return 1 if missing else 0

if __name__ == "__main__":
    raise SystemExit(main())
